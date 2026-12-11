"""Versioned, incremental position atlas; all geometry comes from python-chess."""
import hashlib
import io
import json
from threading import RLock
from time import perf_counter
from uuid import uuid4

import numpy as np

import chess
import chess.pgn

from app.config import data_dir, settings
from app.db.database import db, library_db
from app.engine.position_features import AXES, VECTOR_AXES, FEATURE_VERSION, NOTE, PositionFeatureExtractor, consequences, pos_key, side_name
from app.engine.positional_detectors import PositionalDetector

SOURCES=("game","master","puzzle","repertoire","study","sparring")
PRESETS={
    "balanced": {},
    "structure_first": {"pawn_structure":5,"passed":4,"center_control":3,"space":2},
    "piece_activity": {"activity":5,"bishop_quality":4,"knight_quality":4,"rook_quality":4,"queen_quality":4,"coordination":3},
    "king_attack": {"king_safety":6,"initiative":5,"coordination":3,"queen_quality":3},
    "tactical": {"initiative":5,"coordination":5,"material":4,"activity":3},
}
AXIS_NAMES=dict(activity="Активность",bishop_quality="Качество слона",knight_quality="Качество коня",rook_quality="Качество ладьи",king_safety="Безопасность короля",pawn_structure="Пешечная структура",space="Пространство",center_control="Центр",coordination="Координация",development="Развитие",material="Материальный баланс",initiative="Инициатива",queen_quality="Качество ферзя",passed="Проходные пешки")


def dump(value):
    return json.dumps(value,ensure_ascii=False,separators=(",",":"))


def fingerprint(value):
    return hashlib.sha256(dump(value).encode()).hexdigest()


def parse_board(fen):
    board=chess.Board(fen)
    if not board.is_valid():
        raise ValueError("Некорректная шахматная позиция")
    return board


def _index(conn, board, extractor):
    key=pos_key(board)
    row=conn.execute("SELECT id,feature_version FROM position_index WHERE pos_key=?",(key,)).fetchone()
    if row and row["feature_version"]==FEATURE_VERSION:
        return row["id"]
    features=extractor.extract(board)
    conn.execute("""INSERT INTO position_index(pos_key,fen_sample,phase,pawn_structure,material_bucket,feature_version)
        VALUES(?,?,?,?,?,?) ON CONFLICT(pos_key) DO UPDATE SET fen_sample=excluded.fen_sample,phase=excluded.phase,
        pawn_structure=excluded.pawn_structure,material_bucket=excluded.material_bucket,feature_version=excluded.feature_version""",
        (key,board.fen(),features["phase"],features["pawn_structure"],features["material_bucket"],FEATURE_VERSION))
    pid=conn.execute("SELECT id FROM position_index WHERE pos_key=?",(key,)).fetchone()[0]
    conn.execute("""INSERT OR REPLACE INTO position_features VALUES(?,?,?,?,?,?)""",
        (pid,FEATURE_VERSION,dump(features),dump(features["white"]["scores"]),dump(features["black"]["scores"]),dump(features["vector"])))
    conn.execute("DELETE FROM position_tags WHERE position_id=?",(pid,))
    conn.executemany("INSERT INTO position_tags VALUES(?,?,?)",[(pid,tag,side) for side in ("white","black") for tag in features[side]["tags"]])
    return pid


def _pgn_positions(pgn, variations=False):
    stream=io.StringIO(pgn)
    while (game:=chess.pgn.read_game(stream)) is not None:
        if game.errors:
            raise ValueError("Некорректный PGN")
        board=game.board()
        stack=[(game,board,0)]
        while stack:
            node,board,ply=stack.pop()
            yield board,ply
            for child in reversed(node.variations if variations else node.variations[:1]):
                next_board=board.copy(stack=False)
                next_board.push(child.move)
                stack.append((child,next_board,ply+1))


def _moves(conn, game_id, ply=None):
    return [dict(r) for r in conn.execute("""SELECT m.*,r.cp_before,r.cp,r.mate_before,r.mate,r.best,r.pv,
        r.refutation_pv,r.cpl_loss,r.allowed_motifs,r.missed_motifs FROM moves m LEFT JOIN reviews r USING(game_id,ply)
        WHERE m.game_id=? AND (? IS NULL OR m.ply=?) ORDER BY m.ply""",(game_id,ply,ply))]


def _game_positions(game, moves):
    yield parse_board(game["start_fen"]),0
    for m in moves:
        b=parse_board(m["fen"])
        b.push_uci(m["uci"])
        yield b,m["ply"]


def _finding_rows(conn, game_id, moves):
    detector=PositionalDetector()
    conn.execute("DELETE FROM positional_findings WHERE game_id=?",(game_id,))
    count=0
    for m in moves:
        if m["cp_before"] is None:
            continue
        for finding in detector.detect(parse_board(m["fen"]),m["uci"],m):
            conn.execute("""INSERT INTO positional_findings(game_id,ply,side,detector_id,title,severity,eval_diff_cp,alt_move_uci,alt_move_san,evidence_json,feature_version)
                VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (game_id,m["ply"],m["side"],finding["detector_id"],finding["title"],finding["severity"],finding["eval_diff_cp"],
                 finding["alt_move_uci"],finding["alt_move_san"],dump(finding),FEATURE_VERSION))
            count+=1
    return count


_vector_lock=RLock()
_vector_cache=None


def _vectors(conn):
    """Load a single immutable snapshot of the compact, versioned feature matrix.

    A revision in the same SQLite transaction prevents stale caches across imports,
    concurrent readers and different CHESSLAB_DATA directories.
    """
    global _vector_cache
    revision=conn.execute("SELECT fingerprint FROM atlas_source_state WHERE source_type='__meta__' AND source_id=0").fetchone()
    key=(str(data_dir().resolve()),revision[0],FEATURE_VERSION) if revision else None
    with _vector_lock:
        if key is not None and _vector_cache is not None and _vector_cache[0]==key:
            return _vector_cache[1:]
        ids=[]
        vectors=[]
        for row in conn.execute("SELECT position_id,vector_json FROM position_features WHERE feature_version=? ORDER BY position_id",(FEATURE_VERSION,)):
            v=json.loads(row["vector_json"])
            if len(v)==len(VECTOR_AXES)*2:
                ids.append(row["position_id"])
                vectors.append(v)
        ids=np.asarray(ids,dtype=np.int64)
        vectors=np.asarray(vectors,dtype=np.float64).reshape((-1,len(VECTOR_AXES)*2))
        if key is not None:
            _vector_cache=(key,ids,vectors)
        return ids,vectors


def reindex():
    started=perf_counter()
    extractor=PositionFeatureExtractor()
    username=settings().username.casefold()
    stats=dict(sources=0,changed=0,skipped=0,occurrences_added=0,findings_added=0,errors=[],error_count=0,removed=0)
    seen=set()
    with db() as conn, library_db() as library:
        conn.execute("BEGIN IMMEDIATE")
        # Upgrade the first v14 index in-place on its next incremental pass.
        if not conn.execute("SELECT 1 FROM atlas_source_state WHERE source_type=\'__meta__\' AND source_id=0").fetchone():
            conn.execute("UPDATE position_index SET feature_version=0")
            conn.execute("UPDATE atlas_source_state SET feature_version=0")
        def add(kind,key,signature,positions,side=None,extra=None,review=None):
            seen.add((kind,key))
            stats["sources"]+=1
            signature=fingerprint([signature,side,extra])
            old=conn.execute("SELECT fingerprint,feature_version FROM atlas_source_state WHERE source_type=? AND source_id=?",(kind,key)).fetchone()
            if old and old["fingerprint"]==signature and old["feature_version"]==FEATURE_VERSION:
                stats["skipped"]+=1
                return
            conn.execute("SAVEPOINT atlas_source")
            try:
                conn.execute("DELETE FROM position_occurrences WHERE source_type=? AND source_id=?",(kind,key))
                inserted=0
                for board,ply in positions:
                    if not board.is_valid():
                        raise ValueError("Некорректная позиция")
                    pid=_index(conn,board,extractor)
                    inserted+=conn.execute("""INSERT OR IGNORE INTO position_occurrences(position_id,source_type,source_id,ply,side,extra_json)
                        VALUES(?,?,?,?,?,?)""",(pid,kind,key,ply,side if side in ("white","black") else side_name(board.turn),dump(extra or {}))).rowcount
                findings=_finding_rows(conn,key,review) if review is not None else 0
                conn.execute("INSERT OR REPLACE INTO atlas_source_state VALUES(?,?,?,?)",(kind,key,signature,FEATURE_VERSION))
            except (ValueError,TypeError,KeyError,IndexError) as exc:
                conn.execute("ROLLBACK TO atlas_source")
                conn.execute("RELEASE atlas_source")
                stats["error_count"]+=1
                if len(stats["errors"])<50:
                    stats["errors"].append(dict(source_type=kind,source_id=key,message=str(exc)))
                return
            conn.execute("RELEASE atlas_source")
            stats["changed"]+=1
            stats["occurrences_added"]+=inserted
            stats["findings_added"]+=findings
        for g in conn.execute("SELECT id,white,black,start_fen,pgn FROM games"):
            g=dict(g)
            moves=_moves(conn,g["id"])
            side="white" if username and g["white"].casefold()==username else "black" if username and g["black"].casefold()==username else None
            add("game",g["id"],[g["pgn"],moves],_game_positions(g,moves),side,{"title":g["white"]+" — "+g["black"]},moves)
        for database,table,sign in ((library,"master_games",1),(conn,"master_lessons",-1)):
            for r in database.execute("SELECT id,title,side,pgn FROM "+table):
                add("master",sign*r["id"],r["pgn"],_pgn_positions(r["pgn"]),r["side"],{"title":r["title"]})
        for r in conn.execute("SELECT id,title,kind,side,pgn FROM studies"):
            kind="repertoire" if r["kind"]=="repertoire" else "study"
            add(kind,r["id"],r["pgn"],_pgn_positions(r["pgn"],True),r["side"],{"title":r["title"]})
        def single(fen):
            yield parse_board(fen),0
        for database,table,kind,offset,sign,title_col in (
            (conn,"puzzles","puzzle",0,1,"external_id"),
            (library,"lib_puzzles","puzzle",0,-1,"external_id"),
            (conn,"repertoire_cards","repertoire",0,-1,None),
            (conn,"sparring_positions","sparring",0,1,"title"),
            (library,"sparring_tabiyas","sparring",0,-1,"title"),
            (library,"endgame_lessons","puzzle",1000000000,-1,"title"),
            (library,"exchange_drills","puzzle",2000000000,-1,"slug"),
            (library,"blunder_drills","puzzle",3000000000,-1,"slug"),
            (library,"prophylaxis_drills","puzzle",4000000000,-1,"slug"),
            (library,"evaluation_drills","puzzle",5000000000,-1,"slug"),
            (conn,"own_endgame_lessons","puzzle",1000000000,1,"title"),
            (conn,"own_exchange_drills","puzzle",2000000000,1,"slug"),
            (conn,"own_blunder_drills","puzzle",3000000000,1,"slug"),
            (conn,"own_prophylaxis_drills","puzzle",4000000000,1,"slug"),
        ):
            for r in database.execute("SELECT * FROM "+table):
                add(kind,sign*(offset+r["id"]),r["fen"],single(r["fen"]),
                    r["side"] if "side" in r.keys() else None,{"table":table,"id":r["id"],"title":r[title_col] if title_col else "Карточка репертуара"})
        def run_positions(fen,line):
            board=parse_board(fen)
            yield board.copy(stack=False),0
            for ply,uci in enumerate(json.loads(line),1):
                board.push_uci(uci)
                yield board.copy(stack=False),ply
        for r in conn.execute("""SELECT r.id,r.moves,r.saved_game_id,p.fen,p.title,p.side,p.id AS position_id
            FROM sparring_runs r JOIN sparring_positions p ON p.id=r.position_id"""):
            # Stable JavaScript-safe signed integer ID, separate namespace from template IDs.
            key=-(2**52+int(hashlib.sha256(r["id"].encode()).hexdigest()[:13],16))
            add("sparring",key,[r["fen"],r["moves"]],run_positions(r["fen"],r["moves"]),r["side"],
                {"title":r["title"],"run_id":r["id"],"position_id":r["position_id"],"game_id":r["saved_game_id"]})
        for r in conn.execute("SELECT source_type,source_id FROM atlas_source_state").fetchall():
            key=tuple(r)
            if key[0]!="__meta__" and key not in seen:
                stats["removed"]+=1
                conn.execute("DELETE FROM position_occurrences WHERE source_type=? AND source_id=?",key)
                conn.execute("DELETE FROM atlas_source_state WHERE source_type=? AND source_id=?",key)
        conn.execute("DELETE FROM position_index WHERE NOT EXISTS(SELECT 1 FROM position_occurrences o WHERE o.position_id=position_index.id)")
        if stats["changed"] or stats["removed"] or not conn.execute("SELECT 1 FROM atlas_source_state WHERE source_type=\'__meta__\' AND source_id=0").fetchone():
            conn.execute("INSERT OR REPLACE INTO atlas_source_state VALUES(\'__meta__\',0,?,?)",(uuid4().hex,FEATURE_VERSION))
        stats["positions"]=conn.execute("SELECT count(*) FROM position_index").fetchone()[0]
        stats["occurrences"]=conn.execute("SELECT count(*) FROM position_occurrences").fetchone()[0]
        stats["findings"]=conn.execute("SELECT count(*) FROM positional_findings").fetchone()[0]
    # Warm the read-only numeric index after committing the SQLite transaction.
    with db() as conn:
        conn.execute("BEGIN")
        _vectors(conn)
    stats["elapsed_ms"]=round((perf_counter()-started)*1000,1)
    return stats


def weights(preset):
    if preset not in PRESETS:
        raise ValueError("Неизвестный режим сходства")
    return [PRESETS[preset].get(axis,1) for _ in range(2) for axis in VECTOR_AXES]


def distance(a,b,preset="balanced"):
    w=weights(preset)
    if len(a)!=len(w) or len(b)!=len(w):
        raise ValueError("Несовместимая версия вектора")
    return sum(weight*abs(x-y) for weight,x,y in zip(w,a,b))/sum(w)


def _occurrences(conn,pid,sources,exclude_game_id=None):
    sql="SELECT source_type,source_id,ply,side,extra_json FROM position_occurrences WHERE position_id=?"
    args=[pid]
    if sources:
        sql+=" AND source_type IN ("+",".join("?" for _ in sources)+")"
        args+=sources
    if exclude_game_id is not None:
        sql+=" AND NOT(source_type=\'game\' AND source_id=?)";args.append(exclude_game_id)
    out=[]
    for r in conn.execute(sql+" ORDER BY source_type,source_id,ply LIMIT 12",args):
        item=dict(r);item["extra"]=json.loads(item.pop("extra_json"));out.append(item)
    return out


def search(fen=None, mode="similar", phase="", pawn_structure="", material_bucket="", tags=None, sources=None, preset="balanced", limit=24, piece="", exclude_game_id=None):
    started=perf_counter()
    sources=list(sources or [])
    tags=list(tags or [])
    if any(s not in SOURCES for s in sources):
        raise ValueError("Неизвестный источник")
    if mode not in ("exact","structural","tags","similar"):
        raise ValueError("Неизвестный режим поиска")
    if piece and piece not in "BNRQPK":
        raise ValueError("Неизвестная фигура")
    if not 1<=limit<=100:
        raise ValueError("Лимит поиска: 1–100")
    w=weights(preset)
    board=parse_board(fen) if fen else None
    target=PositionFeatureExtractor().extract(board) if board else None
    if mode=="exact" and board is None:
        raise ValueError("Для точного поиска требуется FEN")
    conditions=["p.feature_version=?","f.feature_version=?"];args=[FEATURE_VERSION,FEATURE_VERSION]
    if mode=="exact":
        conditions.append("p.pos_key=?");args.append(pos_key(board))
    if mode=="structural" and target:
        pawn_structure=pawn_structure or target["pawn_structure"]
        material_bucket=material_bucket or target["material_bucket"]
    if mode=="similar" and target:
        phase=phase or target["phase"]
    for key,value in (("phase",phase),("pawn_structure",pawn_structure),("material_bucket",material_bucket)):
        if value:
            conditions.append("p."+key+"=?");args.append(value)
    for tag in tags:
        conditions.append("EXISTS(SELECT 1 FROM position_tags t WHERE t.position_id=p.id AND t.tag=?)");args.append(tag)
    if sources or exclude_game_id is not None:
        occurrence_conditions=["o.position_id=p.id"]
        if sources:
            occurrence_conditions.append("o.source_type IN ("+",".join("?" for _ in sources)+")");args+=sources
        if exclude_game_id is not None:
            occurrence_conditions.append("NOT(o.source_type='game' AND o.source_id=?)");args.append(exclude_game_id)
        conditions.append("EXISTS(SELECT 1 FROM position_occurrences o WHERE "+" AND ".join(occurrence_conditions)+")")
    if piece:
        # FEN piece placement is case-sensitive via instr; ignore castling fields.
        conditions.append("(instr(substr(p.pos_key,1,instr(p.pos_key,' ')-1),?)>0 OR instr(substr(p.pos_key,1,instr(p.pos_key,' ')-1),?)>0)")
        args.extend([piece,piece.lower()])
    query=" FROM position_index p JOIN position_features f ON f.position_id=p.id WHERE "+" AND ".join(conditions)
    with db() as conn:
        conn.execute("BEGIN")
        if mode=="similar" and target:
            ids,vectors=_vectors(conn)
            candidate_ids=np.fromiter((r[0] for r in conn.execute("SELECT p.id"+query,args)),dtype=np.int64)
            indexes=np.searchsorted(ids,candidate_ids)
            valid=indexes<len(ids)
            indexes=indexes[valid]
            candidate_ids=candidate_ids[valid]
            valid=ids[indexes]==candidate_ids
            indexes=indexes[valid]
            candidate_ids=candidate_ids[valid]
            distances=np.sum(np.abs(vectors[indexes]-np.asarray(target["vector"]))*np.asarray(w),axis=1)/sum(w)
            order=np.lexsort((candidate_ids,distances))[:limit]
            candidate_count=len(candidate_ids)
            chosen=[]
            for i in order:
                pid=int(candidate_ids[i])
                r=conn.execute("SELECT p.*,f.vector_json FROM position_index p JOIN position_features f ON f.position_id=p.id WHERE p.id=?",(pid,)).fetchone()
                chosen.append((float(distances[i]),pid,dict(r)))
        else:
            chosen=[(0 if mode=="exact" else None,r["id"],dict(r)) for r in conn.execute("SELECT p.*,f.vector_json"+query+" ORDER BY p.id LIMIT ?",(*args,limit))]
            candidate_count=None
        items=[]
        for d,pid,r in chosen:
            vector=json.loads(r.pop("vector_json"))
            reasons=[]
            if target:
                if r["pawn_structure"]==target["pawn_structure"]: reasons.append("Одинаковая пешечная структура")
                if r["material_bucket"]==target["material_bucket"]: reasons.append("Одинаковый состав материала")
                for i in sorted(range(len(vector)),key=lambda i:(abs(vector[i]-target["vector"][i]),-w[i]))[:4]:
                    if abs(vector[i]-target["vector"][i])<=.12:
                        reasons.append(AXIS_NAMES[VECTOR_AXES[i%len(VECTOR_AXES)]]+" ("+("белые" if i<len(VECTOR_AXES) else "чёрные")+")")
            occurrences=_occurrences(conn,pid,sources,exclude_game_id)
            items.append({**r,"similarity":round(100*(1-d),1) if d is not None else None,
                "reasons":reasons,"occurrences":occurrences,
                "tags":[dict(t) for t in conn.execute("SELECT tag,side FROM position_tags WHERE position_id=? ORDER BY tag,side",(pid,))]})
    return dict(items=items,note=NOTE,preset=preset,candidate_count=candidate_count,elapsed_ms=round((perf_counter()-started)*1000,2))


def related(fen,preset="balanced",sources=None,game_id=None):
    return search(fen=fen,preset=preset,sources=sources or list(SOURCES),exclude_game_id=game_id,limit=6)


def move_context(game_id,ply):
    with db() as conn:
        row=conn.execute("SELECT * FROM moves WHERE game_id=? AND ply=?",(game_id,ply)).fetchone()
        if not row:
            raise KeyError("Ход не найден")
        m=dict(row)
        review=next(iter(_moves(conn,game_id,ply)),None)
    board=parse_board(m["fen"])
    result=consequences(board,board.parse_uci(m["uci"]))
    result.update(fen=m["fen"],played=m["uci"],findings=PositionalDetector().detect(board,m["uci"],review) if review and review["cp_before"] is not None else [])
    return result


def catalog():
    with db() as conn:
        return dict(positions=conn.execute("SELECT count(*) FROM position_index").fetchone()[0],
            structures=[r[0] for r in conn.execute("SELECT DISTINCT pawn_structure FROM position_index ORDER BY pawn_structure")],
            materials=[r[0] for r in conn.execute("SELECT DISTINCT material_bucket FROM position_index ORDER BY material_bucket")],
            tags=[r[0] for r in conn.execute("SELECT DISTINCT tag FROM position_tags ORDER BY tag")],sources=SOURCES)
