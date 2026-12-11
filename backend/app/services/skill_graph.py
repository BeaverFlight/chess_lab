"""Phase H: observed opportunities, not inferred psychological abilities."""
import hashlib
import json
from collections import defaultdict
from datetime import datetime, timezone

import chess

from app.config import settings
from app.db.database import db, library_db
from app.engine.motif_detector import geometry, see
from app.engine.position_features import PositionFeatureExtractor
from app.engine.positional_detectors import _quiet
from app.services.skill_taxonomy import seed

SOURCES = ("game", "exam", "cognitive", "sparring", "master_game", "puzzle", "repertoire")
WEIGHTS = dict(game=.45, exam=.20, cognitive=.15, sparring=.10, master_game=.05)
TRAINING = ("puzzle", "repertoire")
EXTRACTOR = PositionFeatureExtractor()
THEMES = {
    "fork":"tactics.forks", "вилка":"tactics.forks",
    "pin":"tactics.pins", "связка":"tactics.pins",
    "discoveredattack":"tactics.discovered", "вскрытое нападение":"tactics.discovered",
    "intermezzo":"tactics.intermezzo", "zwischenzug":"tactics.intermezzo",
    "quietmove":"tactics.quiet_combo", "тихий ход":"tactics.quiet_combo",
    "backrankmate":"tactics.mating_nets", "mate":"tactics.mating_nets", "мат":"tactics.mating_nets",
    "hangingpiece":"tactics.blunder_avoidance", "висящая фигура":"tactics.blunder_avoidance",
    "defensivemove":"strategy.prophylaxis", "защитный ход":"strategy.prophylaxis",
    "pawnendgame":"endgame.pawn", "rookendgame":"endgame.rook",
    "bishopendgame":"endgame.minor_pieces", "knightendgame":"endgame.minor_pieces",
    "basicmate":"endgame.basic_mates", "long":"calculation.depth", "verylong":"calculation.depth",
    "exchanges":"strategy.positional_exchanges", "prophylaxis":"strategy.prophylaxis",
}
FINDINGS = {
    "passive_bishop_locked":"strategy.piece_activity", "good_bishop_traded":"strategy.positional_exchanges",
    "knight_on_rim_passive":"strategy.piece_activity", "missed_outpost":"strategy.weak_squares",
    "missed_open_file":"strategy.piece_activity", "king_shield_weakened":"strategy.prophylaxis",
    "structural_damage":"strategy.pawn_structures", "center_surrendered":"strategy.space",
    "piece_left_uncoordinated":"tactics.blunder_avoidance", "missed_quiet_improvement":"strategy.piece_activity",
}

def now():
    return datetime.now(timezone.utc).isoformat()

def decode(value):
    return json.loads(value) if isinstance(value,str) else value

def puzzle_skills(themes):
    result = set()
    # The library stores a JSON list; personal cards use either Lichess
    # whitespace-separated tags or Russian multiword tags joined by a middle dot.
    if isinstance(themes,str):
        try:
            decoded=json.loads(themes)
        except ValueError:
            decoded=themes
        if isinstance(decoded,str):
            if "·" in decoded:
                themes=[tag.strip() for tag in decoded.split("·")]
            elif any(ord(c)>127 for c in decoded):
                themes=[decoded.strip()]
            else:
                themes=decoded.split()
        else:
            themes=decoded
    for tag in themes or []:
        if not isinstance(tag,str): continue
        key = tag.casefold().strip()
        if key in THEMES:
            result.add(THEMES[key])
        if key.startswith("matein") or "мат" in key:
            result.add("tactics.mating_nets")
        for prefix in ("упущенная ", "упущенный ", "упущенное ", "допущенная ", "допущенное "):
            if key.startswith(prefix) and key[len(prefix):] in THEMES:
                result.add(THEMES[key[len(prefix):]])
    return result

def record_opportunity(skill_id, source_type, source_ref, fen, success, *, game_id=None, ply=None,
                       difficulty=None, severity=0, occurred_at=None, connection=None):
    """Idempotent evidence insertion, optionally in the caller's transaction."""
    if source_type not in SOURCES or success not in (0,1):
        raise ValueError("Некорректный источник или результат навыка")
    if not chess.Board(fen).is_valid():
        raise ValueError("Некорректная позиция навыка")
    if connection is None:
        with db() as conn:
            return record_opportunity(skill_id,source_type,source_ref,fen,success,game_id=game_id,
                                      ply=ply,difficulty=difficulty,severity=severity,occurred_at=occurred_at,connection=conn)
    connection.execute("""INSERT INTO skill_opportunities(skill_id,source_type,source_ref,game_id,ply,fen,success,difficulty,severity,occurred_at)
        VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(skill_id,source_type,source_ref) DO UPDATE SET
        game_id=excluded.game_id,ply=excluded.ply,fen=excluded.fen,success=excluded.success,
        difficulty=excluded.difficulty,severity=excluded.severity""",
        (skill_id,source_type,source_ref,game_id,ply,fen,int(success),difficulty,severity,occurred_at or now()))

DRILL_SKILLS = {"exchange":"strategy.positional_exchanges","blunder":"tactics.blunder_avoidance",
                "prophylaxis":"strategy.prophylaxis","calculation":"calculation.visualization"}

def record_puzzle(conn, row, ref, correct):
    for skill in puzzle_skills(row["themes"]):
        record_opportunity(skill,"puzzle",ref,row["fen"],correct,difficulty=row["rating"],connection=conn)

def endgame_skill(board):
    nonpawns=board.occupied & ~(board.kings | board.pawns)
    if not nonpawns and board.pawns: return "endgame.pawn"
    if nonpawns and nonpawns==board.rooks: return "endgame.rook"
    if nonpawns and not (nonpawns & (board.rooks | board.queens)): return "endgame.minor_pieces"
    return None

def sparring_skills(pos):
    board = chess.Board(pos["fen"])
    if pos["goal"] == "mate":
        return {"endgame.basic_mates"}
    if pos["goal"] not in ("win","draw"):
        return set()
    result = {"endgame.conversion_tech"} if pos["goal"]=="win" else {"practical.defense_under_pressure"}
    skill=endgame_skill(board)
    if skill: result.add(skill)
    return result

def record_sparring(conn, pos, run_id, status):
    if status not in ("won","lost"): return
    for skill in sparring_skills(pos):
        record_opportunity(skill,"sparring","sparring:"+run_id,pos["fen"],status=="won",
                           difficulty=pos["bot_elo"],connection=conn)

def bayesian_score(successes, n):
    return 100*(successes+4)/(n+8)

def _combined(breakdown, sources):
    entries = [breakdown[s] for s in sources if s in breakdown]
    n = sum(x["n"] for x in entries)
    return sum(x["score"]*x["n"] for x in entries)/n if n else None

def assessment(counts):
    breakdown = {s:dict(score=bayesian_score(k,n),n=n,raw=100*k/n,successes=k)
                 for s,(k,n) in counts.items() if n}
    n = sum(x["n"] for x in breakdown.values())
    k = sum(x["successes"] for x in breakdown.values())
    # Puzzle and repertoire share the 5% source budget, split by observed sample.
    training = _combined(breakdown,TRAINING)
    game = breakdown.get("game",{}).get("score")
    weighted = [(WEIGHTS[s],x["score"]) for s,x in breakdown.items() if s in WEIGHTS]
    if training is not None: weighted.append((.05,training))
    score = sum(w*v for w,v in weighted)/sum(w for w,v in weighted) if weighted else 50
    gap = training-game if training is not None and game is not None else None
    confidence = "high" if n>=30 else "medium" if n>=10 else "low"
    interpretation = ("Недостаточно наблюдений для вывода о навыке." if not n else
                      "Предварительная оценка: выборка мала." if n<10 else
                      "Оценка успешности в обнаруженных возможностях, не абсолютный уровень игры.")
    if gap is not None and gap>=20:
        interpretation += " Навык распознаётся в задачах с подсказкой контекста, но редко применяется самостоятельно в партиях."
    return dict(composite_score=score,raw_success_rate=100*k/n if n else None,confidence=confidence,
                total_opportunities=n,breakdown=breakdown,transfer_gap=gap,interpretation_ru=interpretation,
                game_score=game,training_score=training)

def find_root_causes(skill_id, conn=None, assessments=None):
    if conn is None:
        with db() as c: return find_root_causes(skill_id,c,assessments)
    if assessments is None:
        assessments={r["skill_id"]:dict(r) for r in conn.execute("SELECT * FROM skill_assessments")}
    edges=defaultdict(list)
    for row in conn.execute("SELECT d.*,s.name_ru FROM skill_dependencies d JOIN skills s ON s.id=d.depends_on_skill_id"):
        edges[row["skill_id"]].append(dict(row))
    found={}
    def visit(key, path, reasons, weight):
        if len(path)>2: return
        for e in edges[key]:
            target=e["depends_on_skill_id"]
            if target in path: continue
            a=assessments.get(target,{})
            chain=reasons+[e["reason_ru"]]
            if a.get("total_opportunities",0) and a["composite_score"]<55:
                candidate=dict(skill_id=target,name_ru=e["name_ru"],score=a["composite_score"],
                               confidence=a["confidence"],n=a["total_opportunities"],reason_ru=" ".join(chain),
                               depth=len(path),weight=weight*e["weight"])
                if target not in found or candidate["depth"]<found[target]["depth"]: found[target]=candidate
            visit(target,path+[target],chain,weight*e["weight"])
    visit(skill_id,[skill_id],[],1)
    return sorted(found.values(),key=lambda x:(x["score"],-x["weight"],x["depth"],x["skill_id"]))

def _pv(board, tokens):
    sim=board.copy(stack=False)
    result=[]
    for token in tokens[:7]:
        try: move=sim.parse_uci(token)
        except (ValueError,TypeError): break
        if not move: break
        result.append((sim.copy(stack=False),move))
        sim.push(move)
    return result

def _threats(board):
    if board.is_check(): return set()
    sim=board.copy(stack=False)
    sim.push(chess.Move.null())
    return {m.to_square for m in sim.generate_legal_captures()
            if sim.piece_type_at(m.to_square) not in (None,chess.PAWN) and see(sim,m)>=200}

def motifs(board, line, mate_before=None):
    result=set()
    if not line: return result
    first=line[0][1]
    for b,m in line[::2]:
        for detected,skill in zip(geometry(b,m),("tactics.forks","tactics.pins","tactics.discovered")):
            if detected: result.add(skill)
        after=b.copy(stack=False); after.push(m)
        if after.is_checkmate(): result.add("tactics.mating_nets")
    if mate_before is not None and mate_before*(1 if board.turn else -1)>0:
        result.add("tactics.mating_nets")
    if len(line)>=3 and not (board.is_capture(first) or board.gives_check(first) or first.promotion):
        b,m=line[2]
        if result or (b.is_capture(m) and see(b,m)>=200):
            result.add("tactics.quiet_combo")
    if len(line)>=3 and board.gives_check(first):
        # A forcing check before a profitable capture of an already available target.
        b,m=line[2]
        if b.is_capture(m) and any(x.to_square==m.to_square for x in board.generate_legal_captures()):
            result.add("tactics.intermezzo")
    threats=_threats(board)
    after=board.copy(stack=False);after.push(first)
    remaining={m.to_square for m in after.generate_legal_captures() if see(after,m)>=200}
    if threats and not (threats & remaining):
        result.update(("strategy.prophylaxis","tactics.blunder_avoidance"))
    elif board.is_check(): result.add("strategy.prophylaxis")
    return result

def positional_opportunities(board, played, line, success, refutation=()):
    """Heuristic evidence from calm critical alternatives, independent of Atlas indexing."""
    if not line or not _quiet(board,200):
        return set()
    first=line[0][1]
    if board.gives_check(first) or (board.is_capture(first) and see(board,first)<0):
        return set()
    side="white" if board.turn else "black"
    before=EXTRACTOR.extract(board)[side]
    actual_line=line if played==first else _pv(board,[played.uci(),*refutation])
    # Use the same calm horizon on both branches for positive evidence.
    # A failed opportunity only needs a calm, legally witnessed best branch.
    leaves=None
    limit=min(5,len(line),len(actual_line)) if success else min(5,len(line))
    for k in range(limit,0,-1):
        best=line[k-1][0].copy(stack=False);best.push(line[k-1][1])
        if not _quiet(best,200): continue
        actual=None
        if success:
            actual=actual_line[k-1][0].copy(stack=False);actual.push(actual_line[k-1][1])
            if not _quiet(actual,200): continue
        leaves=(best,actual)
        break
    if leaves is None: return set()
    b=EXTRACTOR.extract(leaves[0])[side]
    a=EXTRACTOR.extract(leaves[1])[side] if success else b
    result=set()
    mapping={"pawn_structure":"strategy.pawn_structures","activity":"strategy.piece_activity",
             "center_control":"strategy.space","space":"strategy.space","king_safety":"strategy.prophylaxis",
             "bishop_quality":"strategy.piece_activity","rook_quality":"strategy.piece_activity",
             "knight_quality":"strategy.piece_activity"}
    for axis,skill in mapping.items():
        if b["scores"][axis]-before["scores"][axis]>=8 and a["scores"][axis]-before["scores"][axis]>=8:
            result.add(skill)
    for tag,skill in (("knight_outpost","strategy.weak_squares"),("rook_open_file","strategy.piece_activity")):
        if tag not in before["tags"] and tag in a["tags"] and tag in b["tags"]: result.add(skill)
    # Equal-material capture leading to a calm position with a concrete feature gain.
    if board.is_capture(first) and abs(see(board,first))<100 and result and (not success or board.is_capture(played)):
        result.add("strategy.positional_exchanges")
    if 10<=board.fullmove_number<=16 and result and not board.is_capture(first):
        result.add("opening.middlegame_plans")
    return result


def extract_game_opportunities(conn, game, moves, findings=(), practical=None):
    side=game["side"]
    sign=1 if side=="white" else -1
    by_ply=defaultdict(list)
    for finding in findings:
        if finding["side"]==side: by_ply[finding["ply"]].append(finding)
    def emit(skill,m,success,severity=0, suffix=""):
        record_opportunity(skill,"game",f"game:{game['id']}:{m['ply']}"+suffix,m["fen"],success,
                           game_id=game["id"],ply=m["ply"],difficulty=game["black_elo" if side=="white" else "white_elo"],
                           severity=severity,occurred_at=game["played"],connection=conn)
    for m in moves:
        if m["side"]!=side or m["cp_before"] is None or m["cp"] is None: continue
        board=chess.Board(m["fen"])
        try: played=board.parse_uci(m["uci"])
        except ValueError: continue
        loss=m["cpl_loss"]; winloss=m["loss"]
        mate=m["mate_before"]
        missed_mate=bool(mate and mate*sign>0 and not (m["mate"] is not None and (m["mate"]*sign>0 or (m["mate"]==0 and sign*m["cp"]>0))))
        success=1 if loss<=35 and not missed_mate and winloss<10 else 0 if loss>=100 or winloss>=10 or missed_mate else None
        critical=(m["critical_gap_cp"] or 0)>=80 or bool(mate)
        line=_pv(board,decode(m["pv"]) or [])
        if line and line[0][1].uci()!=m["best"]: line=[]
        skills=set()
        if critical and success is not None:
            skills.update(motifs(board,line,mate))
            if success==0:
                allowed=puzzle_skills(m["allowed_motifs"])
                if "tactics.blunder_avoidance" in allowed: skills.add("tactics.blunder_avoidance")
                if "tactics.mating_nets" in allowed: skills.add("strategy.prophylaxis")
            if not mate and line:
                skills.update(positional_opportunities(board,played,line,success,decode(m.get("refutation_pv") or "[]")))
            if m["phase"] in ("opening","Дебют") and line and (board.is_castling(line[0][1]) or
                 (board.piece_type_at(line[0][1].from_square) in (chess.KNIGHT,chess.BISHOP) and
                  chess.square_rank(line[0][1].from_square)==(0 if sign==1 else 7))):
                skills.add("opening.development")
        if critical and success is not None and m["phase"] in ("endgame","Эндшпиль"):
            ending=endgame_skill(board)
            if ending: skills.add(ending)
            if chess.popcount(board.occupied_co[not board.turn])==1 and mate and sign*mate>0:
                skills.add("endgame.basic_mates")
        if success is not None and -450<=sign*m["cp_before"]<=-150 and not mate:
            skills.add("practical.defense_under_pressure")
        if success is not None:
            for skill in skills: emit(skill,m,success,winloss if not success else 0)
        for finding in by_ply[m["ply"]]:
            skill=FINDINGS.get(finding["detector_id"])
            if skill: emit(skill,m,0,finding["eval_diff_cp"])
    if practical is None and game.get("reviewed") and game.get("result") in ("1-0","0-1","1/2-1/2"):
        from app.services.practical_chess import comeback_flags
        sequence=[sign*m[k] for m in moves for k in ("cp_before","cp") if m[k] is not None]
        losing,recovered,winning,clean=comeback_flags(sequence)
        practical=dict(was_losing=losing,comeback_achieved=recovered,was_winning=winning,
                       conversion_clean=int(clean and game["result"]==("1-0" if side=="white" else "0-1")))
    if practical:
        own=[m for m in moves if m["side"]==side and m["cp_before"] is not None]
        for flag,outcome,skill,threshold in (
            ("was_winning","conversion_clean","practical.advantage_conversion",1),
            ("was_losing","comeback_achieved","practical.resistance",-1)):
            if practical[flag] and own:
                from app.engine.evaluator import win_percent
                anchor=next((m for m in own if threshold*(win_percent(sign*m["cp_before"])-50)>=30),None)
                if anchor:
                    emit(skill,anchor,int(practical[outcome]),suffix=":result")
                    if flag=="was_winning" and anchor["phase"] in ("endgame","Эндшпиль"):
                        emit("endgame.conversion_tech",anchor,int(practical[outcome]),suffix=":result")

def _repertoire_game(conn, game, book):
    for m in conn.execute("SELECT * FROM moves WHERE game_id=? AND side=? ORDER BY ply",(game["id"],game["side"])):
        key=(m["side"]," ".join(chess.Board(m["fen"]).fen().split()[:4]))
        expected=book.get(key)
        if expected:
            correct=m["uci"] in expected
            record_opportunity("opening.repertoire_knowledge","game",f"game:{game['id']}:{m['ply']}:book",m["fen"],correct,
                               game_id=game["id"],ply=m["ply"],occurred_at=game["played"],connection=conn)
            if not correct: break

def _book(conn):
    import io
    import chess.pgn
    result=defaultdict(set)
    for row in conn.execute("SELECT side,pgn FROM studies WHERE kind='repertoire'"):
        root=chess.pgn.read_game(io.StringIO(row["pgn"]))
        if not root: continue
        stack=[root]
        while stack:
            node=stack.pop(); board=node.board()
            for child in node.variations:
                if child.nags & {chess.pgn.NAG_MISTAKE,chess.pgn.NAG_BLUNDER}: continue
                if board.turn==(row["side"]=="white"):
                    result[(row["side"]," ".join(board.fen().split()[:4]))].add(child.move.uci())
                stack.append(child)
    return result

def _history_training(conn):
    # Old library progress retains counts, not per-attempt timestamps. Restore the
    # missing aggregate evidence explicitly as historical records, never invent moves.
    with library_db() as lib:
        for p in conn.execute("""SELECT * FROM library_progress WHERE item_type IN
                                  ('puzzle','repertoire','exchange','blunder','prophylaxis','calculation','endgame')""").fetchall():
            kind=p["item_type"]; key=p["item_id"]; difficulty=None
            if kind in ("puzzle","calculation"):
                row=lib.execute("SELECT * FROM lib_puzzles WHERE id=?",(key,)).fetchone()
                if not row: continue
                skills=puzzle_skills(row["themes"]) if kind=="puzzle" else {DRILL_SKILLS[kind]}
                difficulty=row["rating"]
            elif kind=="repertoire":
                row=conn.execute("SELECT * FROM repertoire_cards WHERE id=?",(key,)).fetchone()
                if not row: continue
                skills={"opening.repertoire_knowledge"}
            else:
                table={"exchange":"exchange_drills","blunder":"blunder_drills","prophylaxis":"prophylaxis_drills","endgame":"endgame_lessons"}[kind]
                row=(conn.execute(f"SELECT * FROM own_{table} WHERE id=?",(-key,)).fetchone()
                     if key<0 else lib.execute(f"SELECT * FROM {table} WHERE id=?",(key,)).fetchone())
                if not row: continue
                skills=sparring_skills(row) if kind=="endgame" else {DRILL_SKILLS[kind]}
            source=kind if kind in ("puzzle","repertoire") else "sparring" if kind=="endgame" else "puzzle"
            prefix=f"{kind}:library:{key}:attempt:"
            for skill in skills:
                existing=conn.execute("""SELECT count(*),coalesce(sum(success),0) FROM skill_opportunities
                    WHERE skill_id=? AND source_type=? AND source_ref LIKE ? AND source_ref NOT LIKE ?""",
                    (skill,source,prefix+"%",prefix+"historical:%")).fetchone()
                missing=max(0,p["attempts"]-existing[0]); wins=max(0,min(missing,p["wins"]-existing[1]))
                desired={prefix+f"historical:{i}":int(i<wins) for i in range(missing)}
                old={r["source_ref"]:r["success"] for r in conn.execute("""SELECT source_ref,success FROM skill_opportunities
                       WHERE skill_id=? AND source_type=? AND source_ref LIKE ?""",(skill,source,prefix+"historical:%"))}
                for ref in old.keys()-desired.keys():
                    conn.execute("DELETE FROM skill_opportunities WHERE skill_id=? AND source_type=? AND source_ref=?",
                                 (skill,source,ref))
                for ref,success in desired.items():
                    if old.get(ref)!=success:
                        record_opportunity(skill,source,ref,row["fen"],success,
                                           difficulty=difficulty,occurred_at=p["updated"],connection=conn)
    for row in conn.execute("""SELECT p.*,r.id AS run_id,r.status FROM sparring_runs r
                               JOIN sparring_positions p ON p.id=r.position_id WHERE r.status IN ('won','lost')"""):
        record_sparring(conn,row,row["run_id"],row["status"])

def recalculate(conn, snapshot=False):
    counts=defaultdict(dict)
    for r in conn.execute("""SELECT skill_id,source_type,sum(success) AS k,count(*) AS n
                              FROM skill_opportunities GROUP BY skill_id,source_type"""):
        counts[r["skill_id"]][r["source_type"]]=(r["k"],r["n"])
    # Root category = pooled distinct source events, not an average of child scores.
    for r in conn.execute("""SELECT parent_id,source_type,sum(success) AS k,count(*) AS n FROM
       (SELECT s.parent_id,o.source_type,o.source_ref,min(o.success) AS success
        FROM skill_opportunities o JOIN skills s ON s.id=o.skill_id WHERE s.parent_id IS NOT NULL
        GROUP BY s.parent_id,o.source_type,o.source_ref) GROUP BY parent_id,source_type"""):
        counts[r["parent_id"]][r["source_type"]]=(r["k"],r["n"])
    all_scores={r[0]:assessment(counts[r[0]]) for r in conn.execute("SELECT id FROM skills")}
    timestamp=now()
    for skill,a in all_scores.items():
        causes=find_root_causes(skill,conn,all_scores)
        conn.execute("""INSERT INTO skill_assessments VALUES(?,?,?,?,?,?,?,?,?,?)
          ON CONFLICT(skill_id) DO UPDATE SET composite_score=excluded.composite_score,raw_success_rate=excluded.raw_success_rate,
          confidence=excluded.confidence,total_opportunities=excluded.total_opportunities,breakdown_json=excluded.breakdown_json,
          transfer_gap=excluded.transfer_gap,interpretation_ru=excluded.interpretation_ru,root_cause_json=excluded.root_cause_json,updated_at=excluded.updated_at""",
          (skill,a["composite_score"],a["raw_success_rate"],a["confidence"],a["total_opportunities"],json.dumps(a["breakdown"]),
           a["transfer_gap"],a["interpretation_ru"],json.dumps(causes,ensure_ascii=False),timestamp))
        if snapshot and a["total_opportunities"]:
            conn.execute("""INSERT INTO skill_history(skill_id,snapshot_date,composite_score,game_score,training_score,opportunities)
             VALUES(?,?,?,?,?,?) ON CONFLICT(skill_id,snapshot_date) DO UPDATE SET composite_score=excluded.composite_score,
             game_score=excluded.game_score,training_score=excluded.training_score,opportunities=excluded.opportunities""",
             (skill,timestamp[:10],a["composite_score"],a["game_score"],a["training_score"],a["total_opportunities"]))
    return all_scores

def rebuild(username=None):
    username=settings().username if username is None else username
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        seed(conn)
        book=_book(conn)
        games=[dict(r) for r in conn.execute("""SELECT * FROM games WHERE ?<>'' AND
                 (white=? COLLATE NOCASE OR black=? COLLATE NOCASE)""",(username,username,username))]
        ids={g["id"] for g in games}
        for row in conn.execute("SELECT DISTINCT game_id FROM skill_opportunities WHERE source_type='game'").fetchall():
            if row[0] not in ids: conn.execute("DELETE FROM skill_opportunities WHERE source_type='game' AND game_id IS ?",(row[0],))
        for row in conn.execute("SELECT game_id FROM skill_game_state").fetchall():
            if row[0] not in ids: conn.execute("DELETE FROM skill_game_state WHERE game_id=?",(row[0],))
        changed=0
        book_hash=sorted((k,sorted(v)) for k,v in book.items())
        for game in games:
            gid=game["id"]; game["side"]="white" if game["white"].casefold()==username.casefold() else "black"
            moves=[dict(r) for r in conn.execute("SELECT m.*,r.* FROM moves m JOIN reviews r USING(game_id,ply) WHERE m.game_id=? ORDER BY m.ply",(gid,))]
            findings=[dict(r) for r in conn.execute("SELECT * FROM positional_findings WHERE game_id=? ORDER BY ply,detector_id",(gid,))]
            practical=conn.execute("SELECT * FROM practical_game_metrics WHERE game_id=?",(gid,)).fetchone()
            if practical:
                state=conn.execute("SELECT username FROM dna_source_state WHERE game_id=?",(gid,)).fetchone()
                if not state or state[0].casefold()!=username.casefold(): practical=None
            practical=dict(practical) if practical else None
            fingerprint=hashlib.sha256(json.dumps([3,game["side"],game["played"],game["white_elo"],game["black_elo"],game["reviewed"],game["result"],moves,findings,practical,book_hash],sort_keys=True).encode()).hexdigest()
            old=conn.execute("SELECT fingerprint FROM skill_game_state WHERE game_id=?",(gid,)).fetchone()
            if old and old[0]==fingerprint: continue
            conn.execute("DELETE FROM skill_opportunities WHERE source_type='game' AND game_id=?",(gid,))
            extract_game_opportunities(conn,game,moves,findings,practical)
            _repertoire_game(conn,game,book)
            conn.execute("INSERT INTO skill_game_state VALUES(?,?) ON CONFLICT(game_id) DO UPDATE SET fingerprint=excluded.fingerprint",(gid,fingerprint))
            changed+=1
        _history_training(conn)
        recalculate(conn,True)
        return {"games":len(games),"changed_games":changed,"opportunities":conn.execute("SELECT count(*) FROM skill_opportunities").fetchone()[0]}

def _graph(conn):
    skills=[]
    for row in conn.execute("SELECT s.*,a.* FROM skills s LEFT JOIN skill_assessments a ON a.skill_id=s.id ORDER BY s.parent_id IS NOT NULL,s.sort_order,s.id"):
        item=dict(row)
        if item["skill_id"] is None:
            item.update(assessment({}))
            item["root_causes"]=[]
        else:
            item["breakdown"]=json.loads(item["breakdown_json"])
            item["root_causes"]=json.loads(item["root_cause_json"])
        skills.append(item)
    return {"categories":[dict(root,children=[s for s in skills if s["parent_id"]==root["id"]])
                         for root in skills if root["parent_id"] is None],
            "dependencies":[dict(r) for r in conn.execute("SELECT * FROM skill_dependencies")]}

def graph():
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        recalculate(conn)
        return _graph(conn)

def detail(skill_id):
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        recalculate(conn)
        g=_graph(conn)
        all_skills=[s for root in g["categories"] for s in [root,*root["children"]]]
        skill=next((s for s in all_skills if s["id"]==skill_id),None)
        if skill is None: raise KeyError("Навык не найден")
        evidence={}
        for success in (0,1):
            evidence[str(success)]=[dict(r) for r in conn.execute("""SELECT o.* FROM skill_opportunities o JOIN skills s ON s.id=o.skill_id
                WHERE (s.id=? OR s.parent_id=?) AND success=? ORDER BY occurred_at DESC,o.id DESC LIMIT 10""",(skill_id,skill_id,success))]
        return dict(skill,history=[dict(r) for r in conn.execute("SELECT * FROM skill_history WHERE skill_id=? ORDER BY snapshot_date",(skill_id,))],
                    evidence=evidence,dependencies=[e for e in g["dependencies"] if skill_id in (e["skill_id"],e["depends_on_skill_id"])],
                    related_skills={s["id"]:s["name_ru"] for s in all_skills})
