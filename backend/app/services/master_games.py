import json
from uuid import uuid4

import chess
import chess.engine
import chess.pgn

from app.config import settings
from app.db.database import db, library_db, required, rows
from app.engine.scheduler import engine_session, P1
from app.services import puzzles
from app.services.ai_patcher import validated_game, normalize
from app.services.training import record_progress


def validate_seed(item):
    game = validated_game(item["pgn"])
    nodes = [game, *game.mainline()]
    side = item["side"] == "white"
    if (
        game.headers["Result"] != ("1-0" if side else "0-1")
        or not game.board().is_valid()
    ):
        raise ValueError("Проверьте результат и сторону участника")
    previous = -1
    for stop in item["stops_json"]:
        ply = stop["ply"]
        if not previous < ply < len(nodes) - 1 or nodes[ply].board().turn != side:
            raise ValueError("Остановка не соответствует очереди хода")
        for token in stop["accepted_moves"]:
            normalize(nodes[ply].board(), [token])
        previous = ply
    if not 6 <= len(item["stops_json"]) <= 8:
        raise ValueError("В исторической партии требуется 6–8 остановок")


def catalog():
    with library_db() as conn:
        builtins = [
            dict(r)
            for r in conn.execute(
                "SELECT id,title,collection,side,year,opening FROM master_games ORDER BY id"
            )
        ]
    return builtins + rows(
        "SELECT -id AS id,title,'Уроки от ИИ' AS collection,side FROM master_lessons ORDER BY master_lessons.id DESC"
    )


def lesson(key):
    if key < 0:
        row = required(
            "SELECT title,pgn,side,content AS stops_json FROM master_lessons WHERE id=?",
            (-key,),
        )
    else:
        with library_db() as conn:
            row = conn.execute(
                "SELECT * FROM master_games WHERE id=?", (key,)
            ).fetchone()
        if row is None:
            raise KeyError("Партия мастера не найдена")
    game = validated_game(row["pgn"])
    stops = sorted(json.loads(row["stops_json"]), key=lambda stop: stop["ply"])
    return game, stops, row


def start(key):
    game, stops, row = lesson(key)
    if not stops:
        raise ValueError("Добавьте в урок хотя бы одну остановку")
    nodes = [game, *game.mainline()]
    run = uuid4().hex
    with db() as conn:
        conn.execute("INSERT INTO master_runs(id,lesson_id) VALUES(?,?)", (run, key))
    return dict(
        run=run,
        side=row["side"],
        title=row["title"],
        positions=[
            dict(
                fen=n.board().fen(), san=n.san() if n.parent else "", comment=n.comment
            )
            for n in nodes
        ],
        stops=[{k: s[k] for k in ("ply", "question", "hint")} for s in stops],
    )


async def compare(board, move):
    cfg = settings()
    async with engine_session(cfg,P1) as engine:
        limit = chess.engine.Limit(
            depth=cfg.deep_depth, time=cfg.position_time_limit or None
        )
        if hasattr(engine,"compare_moves"):
            best, played = await engine.compare_moves(board,limit,move)
        else:
            best = await engine.protocol.analyse(board, limit)
            played = await engine.protocol.analyse(board, limit, root_moves=[move])

    def cp(info):
        return info["score"].pov(board.turn).score(mate_score=100000)

    pv = played.get("pv", [])[:5]
    return max(0, cp(best) - cp(played)), [m.uci() for m in pv], board.variation_san(pv)


async def guess(run_id, ply, token):
    run = required("SELECT * FROM master_runs WHERE id=?", (run_id,))
    game, stops, row = lesson(run["lesson_id"])
    if run["finished"] or stops[run["cursor"]]["ply"] != ply:
        raise ValueError("Остановка уже пройдена")
    s = stops[run["cursor"]]
    node = [game, *game.mainline()][ply]
    board = node.board()
    move = board.parse_san(token)
    if move not in board.legal_moves:
        raise ValueError("Нелегальный ход")
    master = node.next().move
    loss, pv, san = None, [], ""
    if move == master or move.uci() in s["accepted_moves"]:
        points = 3
    else:
        loss, pv, san = await compare(board, move)
        points = 2 if loss <= 30 else 0
    advance = bool(points or run["failures"])
    finished = advance and run["cursor"] + 1 == len(stops)
    score = run["score"] + points
    with db() as conn:
        changed = conn.execute(
            """UPDATE master_runs SET cursor=cursor+?,failures=?,score=?,finished=?
            WHERE id=? AND cursor=? AND failures=? AND finished=0""",
            (
                int(advance),
                int(not advance),
                score,
                int(finished),
                run_id,
                run["cursor"],
                run["failures"],
            ),
        ).rowcount
        if not changed:
            raise ValueError("Ответ уже принят")
        from app.services.skill_graph import motifs, record_opportunity
        # Attribute the opportunity to the master move, not the student's error.
        line = [(board, master)]
        detected = motifs(board,line)
        if board.is_check():
            detected.add("strategy.prophylaxis")
        if not detected:
            # The task directly tests selecting a candidate, not depth or visualization.
            detected.add("calculation.candidates")
        for skill in detected:
            record_opportunity(skill,"master_game",f"master:{run_id}:{ply}:{run['failures']}",
                               board.fen(),bool(points),severity=loss or 0,connection=conn)
        if finished:
            record_progress("master", run["lesson_id"], True, score, conn)
    return dict(
        points=points,
        score=score,
        advance=advance,
        finished=finished,
        loss=loss,
        pv=pv,
        line=san,
        master=board.san(master) if advance else "",
        explanation=s["explanation"] if advance else s["hint"],
    )


def collect(key, ply, target):
    game, stops, row = lesson(key)
    if ply not in [s["ply"] for s in stops]:
        raise ValueError("Выберите учебную остановку")
    node = [game, *game.mainline()][ply]
    board = node.board()
    with db() as conn:
        if target == "puzzle":
            key_text = f"master:{key}:{ply}"
            puzzles.insert(
                conn,
                key_text,
                board.fen(),
                [node.next().move.uci()],
                "masterMove",
                None,
                "master",
            )
            return conn.execute(
                "SELECT id FROM puzzles WHERE external_id=?", (key_text,)
            ).fetchone()[0]
        study = chess.pgn.Game()
        study.setup(board)
        study.headers["Event"] = row["title"]
        child = study
        for n in node.mainline():
            child = child.add_main_variation(n.move)
            child.comment = n.comment
        study_id=conn.execute(
            """INSERT INTO studies(title,kind,side,book,pgn)
            VALUES(?,'repertoire',?,'Из партий мастеров',?)""",
            (row["title"] + " · " + str(ply), row["side"], str(study)),
        ).lastrowid
        from app.services.opening_intelligence import sync_studies_to_graph
        sync_studies_to_graph(conn)
        return study_id
