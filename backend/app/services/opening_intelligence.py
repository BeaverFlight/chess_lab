"""Phase J. The opening identity is independent of the engine cache.

PGN remains authoritative for repertoire membership. Inactive graph records retain
annotations and spaced-repetition state across edits/undo. Existing position cards
remain the single source of truth for FSRS, including transposed PGN branches.
"""
import json
import re
from collections import Counter, defaultdict
from statistics import fmean

import chess
import chess.pgn

from app.config import ROOT, settings
from app.db.database import db, library_db
from app.services.repertoire import position_key, read_chapter

SEEDS = ROOT / "backend" / "seeds"
BAD = {chess.pgn.NAG_MISTAKE, chess.pgn.NAG_BLUNDER}
PLAN_FIELDS = ("pawn_structure", "white_plans", "black_plans", "typical_breaks",
               "good_exchanges", "bad_exchanges", "key_squares", "dangers", "sample_master_slugs")


def dump(value):
    return json.dumps(value, ensure_ascii=False)


def seed_items(name):
    return json.loads((SEEDS / (name + ".json")).read_text("utf-8"))["items"]


def board_from_line(line):
    board = chess.Board()
    for token in line:
        board.push(board.parse_uci(token))
    return board


def plan_seeds():
    result = {}
    for item in seed_items("opening_passports"):
        board = board_from_line(item["start_moves_uci"])
        if not board.is_valid() or board.is_game_over():
            raise ValueError("Некорректная табия")
        if set(PLAN_FIELDS) - item["passport"].keys():
            raise ValueError("Неполный паспорт")
        for token in item["training_moves"]:
            board.parse_uci(token)
        result[position_key(board)] = item
    return result


def seed_catalog(conn):
    from app.services.move_preferences import AXES
    for item in seed_items("opening_catalog"):
        board_from_line(item["start_moves_uci"])
        if set(item["style_profile_json"]) != set(AXES):
            raise ValueError("Неполный стилевой профиль")
        cols = ("slug", "side", "family_ru", "eco_prefix", "start_moves_uci",
                "style_profile_json", "target_skills_json", "structures_json", "description_ru")
        values = [dump(item[k]) if isinstance(item[k], (dict, list)) else item[k] for k in cols]
        conn.execute(
            "INSERT INTO opening_catalog(" + ",".join(cols) + ") VALUES(?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(slug) DO UPDATE SET " + ",".join(k + "=excluded." + k for k in cols[1:]), values)


def family_for(opening, eco="", moves=()):
    name = opening.casefold().replace("-", " ")
    tokens = [m["uci"] if not isinstance(m, str) else m for m in moves]
    def prefix(*seq):
        return tokens[:len(seq)] == list(seq)
    if prefix("e2e4", "c7c5") or eco.startswith("B") and eco[1:2] in "23456789" or "sicilian" in name or "сицилиан" in name:
        family = "Сицилианская защита"
        if prefix("e2e4", "c7c5", "c2c3") or "alapin" in name:
            variant = "Алапин"
        elif prefix("e2e4", "c7c5", "f1c4") or "bowdler" in name:
            variant = "Боулер"
        elif "grand prix" in name or "f2f4" in tokens[:5]:
            variant = "Гран-при"
        elif "taimanov" in name or "тайманов" in name or prefix("e2e4","c7c5","g1f3","e7e6","d2d4","c5d4","f3d4","b8c6"):
            variant = "Тайманов"
        elif "accelerated" in name or "ускоренный" in name or prefix("e2e4","c7c5","g1f3","b8c6","d2d4","c5d4","f3d4","g7g6"):
            variant = "Ускоренный дракон"
        elif "najdorf" in name:
            variant = "Найдорф"
        elif "dragon" in name:
            variant = "Дракон"
        elif "closed" in name or prefix("e2e4", "c7c5", "b1c3") and "d2d4" not in tokens[:7]:
            variant = "Закрытая"
        elif "d2d4" in tokens[:7] or "open" in name:
            variant = "Открытая"
        else:
            variant = "Другие системы"
        return family, variant
    families = (
        ("Шотландская партия", ("scotch", "шотланд"), ("C45",)),
        ("Староиндийская защита", ("king's indian defense", "kings indian defense", "староиндий"), ("E6","E7","E8","E9")),
        ("Лондонская система / Цукерторт", ("london", "zukertort", "лондон", "цукерторт"), ()),
        ("Итальянская партия", ("italian", "giuoco", "итальян"), ("C5",)),
        ("Защита Филидора", ("philidor", "филидор"), ("C41",)),
        ("Французская защита", ("french", "француз"), ("C0","C1")),
        ("Каро-Канн", ("caro kann", "каро"), ("B1",)),
        ("Испанская партия", ("ruy lopez", "spanish", "испан"), ("C6","C7","C8","C9")),
        ("Ферзевый гамбит", ("queen's gambit", "queens gambit", "ферзевый гамбит"), ("D2","D3","D4")),
        ("Славянская защита", ("slav", "славян"), ("D1",)),
        ("Английское начало", ("english opening", "английское"), ("A1","A2","A3")),
        ("Защита Нимцовича", ("nimzo indian", "нимцович"), ("E2","E3")),
        ("Скандинавская защита", ("scandinavian", "скандинав"), ("B01",)),
        ("Защита Грюнфельда", ("grunfeld", "grünfeld", "грюнфельд"), ("D8","D9")),
        ("Голландская защита", ("dutch", "голланд"), ("A8","A9")),
        ("Защита двух коней", ("two knights",), ()),
        ("Русская партия", ("petrov", "petroff", "русская партия"), ("C42","C43")),
        ("Дебют Рети", ("reti", "рети"), ("A04","A05","A06","A07","A08","A09")),
    )
    for family, names, _ in families:
        if any(n in name for n in names):
            break
    else:
        family = next((f for f, _, prefixes in families if any(eco.startswith(p) for p in prefixes)), "")
        if not family:
            if prefix("e2e4","e7e6"): family = "Французская защита"
            elif prefix("e2e4","c7c6"): family = "Каро-Канн"
            elif prefix("e2e4","e7e5","g1f3","b8c6","d2d4"): family = "Шотландская партия"
            elif prefix("e2e4","e7e5","g1f3","b8c6","f1c4"): family = "Итальянская партия"
            elif prefix("e2e4","e7e5","g1f3","d7d6"): family = "Защита Филидора"
            elif prefix("d2d4","g8f6","c2c4","g7g6"): family = "Староиндийская защита"
            elif prefix("d2d4") and "c1f4" in tokens[:5]: family = "Лондонская система / Цукерторт"
            elif prefix("d2d4","d7d5","c2c4"): family = "Ферзевый гамбит"
            else: family = "Другие дебюты"
    variant = "Основная / другие линии"
    for word, label in (("exchange","Разменная"),("advance","С продвижением"),("classical","Классическая"),
                        ("marshall","Маршалл"),("berlin","Берлинская"),("four knights","Четырёх коней"),
                        ("modern","Современная"),("fianchetto","Фианкетто")):
        if word in name:
            variant = label
            break
    if family == "Шотландская партия" and len(tokens)>=8:
        variant = {"f8c5":"4…Сc5","g8f6":"4…Кf6"}.get(tokens[7],variant)
    return family, variant


def _node(conn, side, board, family="", label="", seeds=None):
    key = position_key(board)
    seed = (seeds or {}).get(key)
    passport = dump(seed["passport"]) if seed else "{}"
    if seed:
        family, label = seed["family_ru"], seed["label"]
    return conn.execute(
        """INSERT INTO opening_graph_nodes(side,pos_key,fen_sample,opening_family,label,plan_passport_json)
        VALUES(?,?,?,?,?,?) ON CONFLICT(side,pos_key) DO UPDATE SET active=1,
        opening_family=CASE WHEN opening_graph_nodes.opening_family='' THEN excluded.opening_family ELSE opening_graph_nodes.opening_family END,
        label=CASE WHEN opening_graph_nodes.label='' THEN excluded.label ELSE opening_graph_nodes.label END,
        plan_passport_json=CASE WHEN opening_graph_nodes.plan_passport_json='{}' THEN excluded.plan_passport_json ELSE opening_graph_nodes.plan_passport_json END
        RETURNING id""", (side,key,board.fen(),family,label,passport)).fetchone()[0]


def refresh_fsrs(conn, side=None):
    # Position-level scheduling: every acceptable move from a position shares a card.
    conn.execute("""UPDATE opening_graph_edges AS e SET (fsrs_card,due)=(
        SELECT p.fsrs_card,p.due FROM opening_graph_nodes n
        JOIN repertoire_cards c ON c.side=n.side AND c.position_key=n.pos_key
        JOIN library_progress p ON p.item_type='repertoire' AND p.item_id=c.id
        WHERE n.id=e.from_node_id) WHERE (? IS NULL OR e.side=?)""", (side,side))


def sync_studies_to_graph(conn):
    seeds = plan_seeds()
    conn.execute("UPDATE opening_graph_nodes SET active=0")
    conn.execute("UPDATE opening_graph_edges SET active=0")
    conn.execute("DELETE FROM opening_graph_sources")
    eligible=set()
    for study in conn.execute("SELECT * FROM studies WHERE kind='repertoire' ORDER BY updated,id").fetchall():
        if study["side"] not in ("white","black"):
            continue
        game = read_chapter(study["pgn"])
        side = study["side"]
        family, _ = family_for(game.headers.get("Opening",""),game.headers.get("ECO",""),
                               [m.uci() for m in game.mainline_moves()])
        board = game.board()
        stack = [(game,board,_node(conn,side,board,seeds=seeds),True)]
        while stack:
            parent, board, from_id, usable = stack.pop()
            for index, child in enumerate(parent.variations):
                san = board.san(child.move)
                after = board.copy(stack=False)
                after.push(child.move)
                to_id = _node(conn,side,after,family,seeds=seeds)
                quality = "bad" if child.nags & BAD else "main" if index==0 else "sideline"
                comment, _, stop = re.sub(r"\[%c(?:al|sl) [^\]]+\]", "", child.comment).partition("[STOP]")
                arrows = [[chess.square_name(a.tail),chess.square_name(a.head),a.color] for a in child.arrows()]
                edge = conn.execute("""INSERT INTO opening_graph_edges(side,from_node_id,to_node_id,move_uci,move_san,quality,comment,stop_rule,arrows_json)
                  VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(side,from_node_id,move_uci) DO UPDATE SET active=1,
                  quality=CASE WHEN opening_graph_edges.custom=1 THEN opening_graph_edges.quality WHEN opening_graph_edges.active=1 AND opening_graph_edges.quality<>'bad' AND excluded.quality='bad' THEN opening_graph_edges.quality ELSE excluded.quality END,
                  comment=CASE WHEN excluded.comment='' THEN opening_graph_edges.comment ELSE excluded.comment END,
                  stop_rule=CASE WHEN excluded.stop_rule='' THEN opening_graph_edges.stop_rule ELSE excluded.stop_rule END,
                  arrows_json=CASE WHEN excluded.arrows_json='[]' THEN opening_graph_edges.arrows_json ELSE excluded.arrows_json END
                  RETURNING id""",(side,from_id,to_id,child.move.uci(),san,quality,comment.strip(),stop.strip(),dump(arrows))).fetchone()[0]
                conn.execute("INSERT OR IGNORE INTO opening_graph_sources VALUES(?,?)",(edge,study["id"]))
                usable_child=usable and quality!="bad"
                if usable_child: eligible.add(edge)
                stack.append((child,after,to_id,usable_child))
    # Materialize cards only along non-mistake PGN branches, as in the legacy daily trainer.
    answers=defaultdict(set)
    for row in conn.execute("""SELECT n.side,n.pos_key,n.fen_sample,e.id,e.move_uci
        FROM opening_graph_nodes n JOIN opening_graph_edges e ON e.from_node_id=n.id
        WHERE n.active=1 AND e.active=1 AND e.quality<>'bad'"""):
        if row["id"] in eligible and chess.Board(row["fen_sample"]).turn == (row["side"]=="white"):
            answers[(row["side"],row["pos_key"],row["fen_sample"])].add(row["move_uci"])
    for key,moves in answers.items():
        conn.execute("""INSERT INTO repertoire_cards(side,position_key,fen,moves) VALUES(?,?,?,?)
            ON CONFLICT(side,position_key) DO UPDATE SET moves=excluded.moves""",(*key,dump(sorted(moves))))
    refresh_fsrs(conn)


def _graph(conn, side):
    nodes = {r["id"]:dict(r) for r in conn.execute("SELECT * FROM opening_graph_nodes WHERE side=? AND active=1",(side,))}
    edges = defaultdict(list)
    incoming = defaultdict(list)
    for row in conn.execute("SELECT * FROM opening_graph_edges WHERE side=? AND active=1 ORDER BY id",(side,)):
        edge = dict(row)
        edges[edge["from_node_id"]].append(edge)
        incoming[edge["to_node_id"]].append(edge)
    return nodes,edges,incoming


def _paths(node_id, incoming, limit=100):
    # Cycles can exist in real PGN. Enumerate simple paths, bounded for display.
    result=[]
    stack=[(node_id,[],{node_id})]
    while stack and len(result)<limit:
        current, path, seen=stack.pop()
        parents=[e for e in incoming[current] if e["from_node_id"] not in seen]
        if not parents:
            result.append(list(reversed(path)))
        for edge in parents:
            parent=edge["from_node_id"]
            stack.append((parent,[*path,edge["move_san"]],seen|{parent}))
    return result, bool(stack)


def graph_node(side, fen):
    board=chess.Board(fen)
    if not board.is_valid(): raise ValueError("Некорректная позиция")
    with db() as conn:
        nodes,edges,incoming=_graph(conn,side)
        node=next((n for n in nodes.values() if n["pos_key"]==position_key(board)),None)
        if not node: return None
        nid=node["id"]
        paths,truncated=_paths(nid,incoming)
        # Always expose current canonical FSRS (including daily training reviews).
        card=conn.execute("""SELECT p.fsrs_card,p.due FROM repertoire_cards c
            LEFT JOIN library_progress p ON p.item_type='repertoire' AND p.item_id=c.id
            WHERE c.side=? AND c.position_key=?""",(side,node["pos_key"])).fetchone()
        result=dict(node,passport=json.loads(node["plan_passport_json"]),edges=edges[nid],
                    transposition_parents=incoming[nid],paths=paths,paths_truncated=truncated,
                    fsrs_card=card["fsrs_card"] if card else None,due=card["due"] if card else None)
        for e in result["edges"]:
            e.update(fsrs_card=result["fsrs_card"],due=result["due"])
    with library_db() as content:
        slugs=result["passport"].get("sample_master_slugs",[])
        result["master_examples"]=[dict(r) for r in content.execute(
            "SELECT id,slug,title,opening FROM master_games WHERE slug IN (SELECT value FROM json_each(?))",
            (dump(slugs),))]
    return result


def edit_node(node_id, label, passport):
    with db() as conn:
        if passport is not None:
            if set(passport)!=set(PLAN_FIELDS) or not isinstance(passport["pawn_structure"],str) or not passport["pawn_structure"].strip() or any(
                not isinstance(passport[k],list) or any(not isinstance(v,str) for v in passport[k]) for k in PLAN_FIELDS[1:]):
                raise ValueError("Некорректная структура паспорта")
            if any(not passport[k] or not all(v.strip() for v in passport[k]) for k in ("white_plans","black_plans")):
                raise ValueError("Укажите планы обеих сторон")
        cur=conn.execute("UPDATE opening_graph_nodes SET label=coalesce(?,label),plan_passport_json=coalesce(?,plan_passport_json) WHERE id=? AND active=1",
                         (label,dump(passport) if passport is not None else None,node_id))
        if not cur.rowcount: raise KeyError("Узел не найден")
    return {"id":node_id}


def edit_edge(edge_id, quality, comment, stop_rule):
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        edge=conn.execute("""SELECT e.*,n.pos_key FROM opening_graph_edges e JOIN opening_graph_nodes n
            ON n.id=e.from_node_id WHERE e.id=? AND e.active=1""",(edge_id,)).fetchone()
        if not edge: raise KeyError("Ребро не найдено")
        # Update every PGN occurrence too: exported chapters and shared notes agree.
        new_comment=edge["comment"] if comment is None else comment
        new_stop=edge["stop_rule"] if stop_rule is None else stop_rule
        new_quality=edge["quality"] if quality is None else quality
        _rewrite_occurrences(conn,edge,False,new_comment,new_stop,new_quality)
        conn.execute("""UPDATE opening_graph_edges SET quality=?,comment=?,stop_rule=?,custom=1
            WHERE id=?""",(new_quality,new_comment,new_stop,edge_id))
        sync_studies_to_graph(conn)
    return {"id":edge_id}


def _personal_games(conn, username, side, category=""):
    if not username: return []
    return conn.execute(f"SELECT * FROM games WHERE {side}=? COLLATE NOCASE AND (?='' OR category=?) ORDER BY played DESC,id DESC",
                        (username,category,category)).fetchall()


def _moves(conn, game_id):
    return conn.execute("""SELECT m.*,r.strict_accuracy,r.cp_before,r.cp,r.mate_before,r.mate
        FROM moves m LEFT JOIN reviews r USING(game_id,ply) WHERE m.game_id=? ORDER BY ply""",(game_id,)).fetchall()


def _mean(values):
    values=[v for v in values if v is not None]
    return round(fmean(values),2) if values else None


def _result(games, side):
    completed=[g["result"] for g in games if g["result"] in ("1-0","0-1","1/2-1/2")]
    wins=completed.count("1-0" if side=="white" else "0-1")
    losses=completed.count("0-1" if side=="white" else "1-0")
    draws=len(completed)-wins-losses
    n=len(completed)
    def pct(v): return round(100*v/n,1) if n else None
    return dict(games=len(games),completed_games=n,win_pct=pct(wins),draw_pct=pct(draws),loss_pct=pct(losses),score_pct=pct(wins+.5*draws))


def _lookups(conn, side):
    nodes,edges,_=_graph(conn,side)
    by_key={n["pos_key"]:n["id"] for n in nodes.values()}
    options={k:{e["move_uci"] for e in es if e["quality"]!="bad"} for k,es in edges.items()}
    return by_key,options


def exit_info(moves, by_key, options):
    covered=0
    exit_move=None
    for m in moves:
        nid=by_key.get(" ".join(m["fen"].split()[:4]))
        if nid is None or m["uci"] not in options.get(nid,set()):
            exit_move=m
            break
        covered+=1
    return covered,exit_move


def loss_after_exit(moves, index, side):
    # Five full moves = ten halfmoves, including the exit move.
    if index+9>=len(moves): return None
    before,after=moves[index],moves[index+9]
    if before["cp_before"] is None or after["cp"] is None or before["mate_before"] is not None or after["mate"] is not None:
        return None
    if abs(before["cp_before"])>=10000 or abs(after["cp"])>=10000: return None
    return max(0, (1 if side=="white" else -1)*(before["cp_before"]-after["cp"])/100)


def passports(side, category="", username=None):
    username=settings().username if username is None else username
    groups=defaultdict(list)
    with db() as conn:
        by_key,options=_lookups(conn,side)
        for g in _personal_games(conn,username,side,category):
            moves=_moves(conn,g["id"])
            family,variant=family_for(g["opening"],g["eco"],moves)
            covered,exit_move=exit_info(moves,by_key,options)
            opening=[m["strict_accuracy"] for m in moves if m["side"]==side and m["phase"] in ("opening","Дебют") and m["cp_before"] is not None]
            middle=[m["strict_accuracy"] for m in moves if m["side"]==side and m["phase"] in ("middle","middlegame","Миттельшпиль") and m["cp_before"] is not None]
            game=dict(g)
            # Use the indexed Phase F structure at the first middlegame, with a
            # deterministic fallback when the atlas has not yet been built.
            first_middle=next((m for m in moves if m["phase"] in ("middle","middlegame","Миттельшпиль")),None)
            if first_middle:
                indexed=conn.execute("""SELECT i.pawn_structure FROM position_occurrences o
                  JOIN position_index i ON i.id=o.position_id JOIN position_features f ON f.position_id=i.id
                  WHERE o.source_type='game' AND o.source_id=? AND i.fen_sample GLOB ? LIMIT 1""",
                  (g["id"]," ".join(first_middle["fen"].split()[:4])+" *")).fetchone()
                if indexed: game["pawn_structure"]=indexed[0]
                elif not game["pawn_structure"]:
                    from app.services.pawn_structures import classify_pawn_structure
                    game["pawn_structure"]=classify_pawn_structure(chess.Board(first_middle["fen"]),side)
            groups[family].append((game,variant,covered,exit_move,opening,middle))
    gaps_by_family=defaultdict(list)
    for gap in gaps(side,category,username):
        gaps_by_family[gap["opening_family"]].append(gap)
    result=[]
    for family,items in groups.items():
        games=[g for g,*_ in items]
        variants=defaultdict(list)
        for g,v,*_ in items: variants[v].append(g)
        result.append(dict(family=family,side=side,**_result(games,side),
            repertoire_coverage_pct=round(100*sum(x[2]>=6 for x in items)/len(items),1),
            avg_exit_fullmove=_mean([chess.Board(x[3]["fen"]).fullmove_number for x in items if x[3] is not None and x[2]>0]),
            opening_accuracy=_mean([v for x in items for v in x[4]]),
            middlegame_accuracy=_mean([v for x in items for v in x[5]]),
            opening_samples=sum(len(x[4]) for x in items),middlegame_samples=sum(len(x[5]) for x in items),
            exit_samples=sum(x[3] is not None and x[2]>0 for x in items),
            variants=sorted([dict(name=v,**_result(gs,side),examples=[g["id"] for g in gs[:5]]) for v,gs in variants.items()],key=lambda v:-v["games"]),
            structures=[dict(name=k,games=n) for k,n in Counter(g["pawn_structure"] for g in games if g["pawn_structure"]).most_common(5)],
            problem_replies=gaps_by_family[family][:3],examples=[g["id"] for g in games[:8]]))
    return sorted(result,key=lambda x:(-x["games"],x["family"]))


def priority_score(frequency_pct, loss):
    return frequency_pct*max(.2,loss if loss is not None else .2)


def gaps(side, category="", username=None):
    username=settings().username if username is None else username
    branches=defaultdict(list)
    visits=Counter()
    with db() as conn:
        nodes,_,_=_graph(conn,side)
        by_key,options=_lookups(conn,side)
        personal=_personal_games(conn,username,side,category)
        total=len(personal)
        for g in personal:
            moves=_moves(conn,g["id"])
            family,_=family_for(g["opening"],g["eco"],moves)
            seen=set()
            for i,m in enumerate(moves[:30]):
                if m["side"]==side: continue
                nid=by_key.get(" ".join(m["fen"].split()[:4]))
                if nid is None: continue
                if nid not in seen: visits[nid]+=1; seen.add(nid)
                key=(nid,m["uci"])
                if any(x["game_id"]==g["id"] for x in branches[key]): continue
                # For known replies measure drift only after the actual subsequent
                # exit, not from an arbitrary well-prepared opponent move.
                exit_index=next((j for j in range(i,len(moves)) if moves[j]["uci"] not in options.get(
                    by_key.get(" ".join(moves[j]["fen"].split()[:4])),set())),None)
                loss=loss_after_exit(moves,exit_index,side) if exit_index is not None else None
                branches[key].append(dict(game_id=g["id"],ply=m["ply"],san=m["san"],fen=m["fen"],family=family,
                    exit_ply=moves[exit_index]["ply"] if exit_index is not None else None,loss=loss,result=g["result"]))
    result=[]
    for (nid,uci),items in branches.items():
        missing=uci not in options.get(nid,set())
        stats=_result(items,side)
        loss=_mean([x["loss"] for x in items])
        if not missing and not (len(items)>=3 and (loss is not None and loss>=.8 or stats["score_pct"] is not None and stats["score_pct"]<40)):
            continue
        freq=100*len(items)/total
        local_frequency=100*len(items)/visits[nid]
        score=priority_score(freq,loss)
        result.append(dict(node_id=nid,move_uci=uci,move_san=items[0]["san"],fen=items[0]["fen"],
            opening_family=Counter(x["family"] for x in items).most_common(1)[0][0],
            missing=missing,frequency_pct=round(freq,2),conditional_frequency_pct=round(local_frequency,2),games=len(items),position_games=visits[nid],
            avg_eval_loss_after_exit_pawns=loss,evaluated_games=sum(x["loss"] is not None for x in items),
            score_pct=stats["score_pct"],priority_score=round(score,2),
            priority="Высокий" if score>=30 else "Средний" if score>=10 else "Низкий",
            examples=items[:5],label=nodes[nid]["label"]))
    return sorted(result,key=lambda x:(-x["priority_score"],-x["games"],x["node_id"],x["move_uci"]))


def add_branch(node_id, move_uci, quality="main"):
    # Store a legal PGN branch anchored at the actual position, not synthetic engine keys.
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        node=conn.execute("SELECT * FROM opening_graph_nodes WHERE id=? AND active=1",(node_id,)).fetchone()
        if not node: raise KeyError("Узел не найден")
        board=chess.Board(node["fen_sample"])
        move=board.parse_uci(move_uci)
        old=conn.execute("SELECT id FROM opening_graph_edges WHERE from_node_id=? AND move_uci=? AND active=1",(node_id,move_uci)).fetchone()
        if old: return {"id":old[0],"existing":True}
        game=chess.pgn.Game()
        game.setup(board)
        child=game.add_variation(move)
        if quality=="bad": child.nags.add(chess.pgn.NAG_MISTAKE)
        study=conn.execute("INSERT INTO studies(title,kind,side,book,pgn) VALUES(?,'repertoire',?,'Дебютная лаборатория',?)",
            ("Ветка: "+board.san(move),node["side"],str(game))).lastrowid
        sync_studies_to_graph(conn)
        eid=conn.execute("SELECT id FROM opening_graph_edges WHERE from_node_id=? AND move_uci=?",(node_id,move_uci)).fetchone()[0]
        if quality!="main":
            conn.execute("UPDATE opening_graph_edges SET quality=?,custom=1 WHERE id=?",(quality,eid))
            sync_studies_to_graph(conn)
        return {"id":eid,"study_id":study,"existing":False}


def recommendations(side, username=None):
    from app.services import style_analysis,skill_graph
    username=settings().username if username is None else username
    profile=style_analysis.profile(username,side=side)
    dimensions=profile["dimensions"]
    axis_stats=profile.get("axis_stats",{})
    skills={s["id"]:s for root in skill_graph.graph()["categories"] for s in root["children"]}
    weaknesses={k:v for k,v in skills.items() if v["total_opportunities"]>=10 and v["composite_score"]<60}
    with library_db() as conn:
        catalog=[dict(r) for r in conn.execute("SELECT * FROM opening_catalog WHERE side=? ORDER BY slug",(side,))]
    fit,development=[],[]
    for item in catalog:
        for k in ("start_moves_uci","style_profile_json","target_skills_json","structures_json"):
            item[k]=json.loads(item[k])
        target=item["style_profile_json"]
        shared=[k for k in target if dimensions.get(k) is not None and axis_stats.get(k,{}).get("n",0)>=10]
        eff=profile.get("preference_vs_eff",{})
        # Macro efficiency is a modest modifier, not a fabricated axis-level result.
        macro="attack" if target["attack_vs_defense"]>=65 else "defense" if target["attack_vs_defense"]<=35 else "positional"
        efficiency=eff.get(macro,{}).get("effectiveness_score")
        similarity=100-fmean(abs(dimensions[k]-target[k]) for k in shared) if shared else None
        if similarity is not None and len(shared)>=3:
            score=similarity if efficiency is None else .85*similarity+.15*efficiency
            fit.append(dict(**item,score=round(score,1),common_axes=len(shared),
                explanation=f"Совпадение по {len(shared)} осям Chess DNA: {similarity:.1f}%. "+
                (f"Эффективность типа решений: {efficiency:.1f}%. " if efficiency is not None else "")+item["description_ru"]))
        weak=[weaknesses[k] for k in item["target_skills_json"] if k in weaknesses]
        if weak:
            score=fmean(60-v["composite_score"] for v in weak)*len(weak)
            development.append(dict(**item,score=round(score,1),
                explanation="Навыки для развития: "+", ".join(v["name_ru"] for v in weak)+". "+item["description_ru"]))
    return dict(style=sorted(fit,key=lambda x:-x["score"])[:6],development=sorted(development,key=lambda x:-x["score"])[:6],
                choice_points=profile["n_choice_points"],weak_skills=len(weaknesses),
                note="Профили каталога — экспертные ориентиры, не прогноз рейтинга. Без достаточной выборки рекомендации не выдумываются.")


def generate_plan_drills(node_id):
    import random
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        node=conn.execute("SELECT * FROM opening_graph_nodes WHERE id=? AND active=1",(node_id,)).fetchone()
        if not node: raise KeyError("Узел не найден")
        passport=json.loads(node["plan_passport_json"])
        seed=plan_seeds().get(node["pos_key"])
        board=chess.Board(node["fen_sample"])
        turn="white" if board.turn else "black"
        if not passport.get(turn+"_plans") or not passport.get(node["side"]+"_plans"):
            raise ValueError("Сначала заполните паспорт планов обеих сторон")
        correct=passport[turn+"_plans"][0]
        if seed:
            distractors=seed["distractors"]
            training_moves=seed["training_moves"]
            move_question=seed["move_question"]
            explanation=seed["explanation"]
        else:
            training_moves=[r[0] for r in conn.execute("""SELECT move_uci FROM opening_graph_edges
                WHERE from_node_id=? AND active=1 AND quality IN ('main','sideline')""",(node_id,))]
            if not training_moves:
                raise ValueError("Добавьте в граф хотя бы одно проверенное продолжение для тренировки своей табии")
            distractors=["Играть первый попавшийся шах, не оценивая структуру.",
                         "Делать ходы пешками, не учитывая угрозы и развитие."]
            move_question="Найдите одно из подготовленных продолжений, реализующих ваш план."
            explanation="Проверяется совпадение с вашим авторским репертуаром, а не единственный лучший ход по Stockfish."
        options=list(dict.fromkeys([correct,*distractors]))
        random.shuffle(options)
        for m in training_moves: board.parse_uci(m)
        sparring=conn.execute("""INSERT INTO sparring_positions(title,kind,fen,side,bot_elo,goal,move_limit,hint)
          VALUES(?,'tabiya',?,?,1500,'practice',18,?)""",
          ("Планы: "+node["label"],board.fen(),node["side"],passport[node["side"]+"_plans"][0])).lastrowid
        payload=dict(fen=board.fen(),side=turn,question="Какой план соответствует структуре?",options=options,
                     correct=correct,move_question=move_question,moves=training_moves,
                     explanation=explanation,sparring_id=sparring)
        session=conn.execute("INSERT INTO opening_plan_sessions(node_id,sparring_id,payload_json) VALUES(?,?,?)",
                             (node_id,sparring,dump(payload))).lastrowid
        return dict(id=session,**{k:v for k,v in payload.items() if k not in ("correct","moves","explanation")})


def finish_plan(session_id, plan, move_uci):
    from app.services.skill_graph import record_opportunity
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row=conn.execute("SELECT * FROM opening_plan_sessions WHERE id=?",(session_id,)).fetchone()
        if not row: raise KeyError("Тренировка не найдена")
        if row["completed"]: raise ValueError("Тренировка уже завершена")
        payload=json.loads(row["payload_json"])
        chess.Board(payload["fen"]).parse_uci(move_uci)
        if plan not in payload["options"]: raise ValueError("Выберите один из предложенных планов")
        correct_plan=plan==payload["correct"]
        correct_move=move_uci in payload["moves"]
        for skill,success,part in (("opening.middlegame_plans",correct_plan,"plan"),("opening.middlegame_plans",correct_move,"move")):
            record_opportunity(skill,"repertoire",f"opening-plan:{session_id}:{part}",payload["fen"],success,connection=conn)
        conn.execute("UPDATE opening_plan_sessions SET completed=1 WHERE id=?",(session_id,))
        return dict(correct_plan=correct_plan,correct_move=correct_move,correct=payload["correct"],moves=payload["moves"],
                    explanation=payload["explanation"],sparring_id=payload["sparring_id"])


def _rewrite_occurrences(conn,edge,delete,comment="",stop="",quality="main"):
    studies=conn.execute("""SELECT s.* FROM studies s JOIN opening_graph_sources src ON src.study_id=s.id
        WHERE src.edge_id=?""",(edge["id"],)).fetchall()
    for study in studies:
        game=read_chapter(study["pgn"])
        stack=[game]
        while stack:
            parent=stack.pop()
            key=position_key(parent.board())
            for child in list(parent.variations):
                if key==edge["pos_key"] and child.move.uci()==edge["move_uci"]:
                    if delete:
                        parent.remove_variation(child)
                        continue
                    # Keep graphical annotations while editing prose.
                    arrows=child.arrows()
                    child.comment=comment + (" [STOP] "+stop if stop else "")
                    child.set_arrows(arrows)
                    child.nags.difference_update(BAD)
                    if quality=="bad": child.nags.add(chess.pgn.NAG_MISTAKE)
                stack.append(child)
        conn.execute("UPDATE studies SET pgn=?,updated=CURRENT_TIMESTAMP WHERE id=?",(str(game),study["id"]))


def delete_edge(edge_id):
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        edge=conn.execute("""SELECT e.*,n.pos_key FROM opening_graph_edges e JOIN opening_graph_nodes n
          ON n.id=e.from_node_id WHERE e.id=? AND e.active=1""",(edge_id,)).fetchone()
        if not edge: raise KeyError("Ребро не найдено")
        _rewrite_occurrences(conn,edge,True)
        sync_studies_to_graph(conn)
    return {"id":edge_id,"deleted":True}


def import_tabiya(slug,side):
    item=next((v for v in seed_items("opening_passports") if v["slug"]==slug),None)
    if not item: raise KeyError("Табия не найдена")
    return import_line(item["label"],item["start_moves_uci"],side)


def import_catalog(slug,side):
    item=next((v for v in seed_items("opening_catalog") if v["slug"]==slug and v["side"]==side),None)
    if not item: raise KeyError("Дебют не найден")
    return import_line(item["family_ru"],item["start_moves_uci"],side)


def import_line(title,line,side):
    game=chess.pgn.Game()
    node=game
    board=game.board()
    for token in line:
        move=board.parse_uci(token)
        node=node.add_variation(move)
        board.push(move)
    pgn=str(game)
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        existing=conn.execute("SELECT id FROM studies WHERE kind='repertoire' AND side=? AND pgn=?",(side,pgn)).fetchone()
        study_id=existing[0] if existing else conn.execute("""INSERT INTO studies(title,kind,side,book,pgn)
            VALUES(?,'repertoire',?,'Дебютная лаборатория',?)""",(title,side,pgn)).lastrowid
        sync_studies_to_graph(conn)
        nid=conn.execute("SELECT id FROM opening_graph_nodes WHERE side=? AND pos_key=?",(side,position_key(board))).fetchone()[0]
    return {"study_id":study_id,"node_id":nid,"ply":len(line)}
