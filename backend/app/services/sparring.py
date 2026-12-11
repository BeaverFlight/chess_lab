import json
from uuid import uuid4

import chess
import chess.engine

from app.config import settings
from app.db.database import db, required
from app.engine.uci_manager import UciEngine
from app.engine.scheduler import engine_session as scheduled_session, P1

# FEN, task objective, player move budget, coaching hint.
GYM = [
    (
        "Мат ферзём",
        "8/8/4k3/8/3K4/8/1Q6/8 w - - 0 1",
        "mate",
        12,
        "Ограничивайте короля и оставляйте ему поле до подхода своего короля.",
    ),
    (
        "Мат ладьёй",
        "8/8/4k3/8/3K4/8/1R6/8 w - - 0 1",
        "mate",
        16,
        "Отрезайте горизонталь, приближая короля.",
    ),
    (
        "Дальняя оппозиция",
        "8/4k3/8/8/4K3/4P3/8/8 w - - 0 1",
        "win",
        30,
        "Пройдите королём к ключевому полю пешки.",
    ),
    (
        "Квадрат пешки",
        "8/8/P7/8/6k1/8/6K1/8 w - - 0 1",
        "win",
        20,
        "Сосчитайте темпы до превращения.",
    ),
    (
        "Активный слон",
        "8/4bk2/Pp1p1p2/3Pp1p1/2P1P1P1/1P3K2/5B2/8 w - - 0 1",
        "win",
        35,
        "Ищите вторжение короля и мишени на цвете слона.",
    ),
    (
        "Филидор: оборона",
        "4k3/8/r7/4PK2/8/8/8/7R b - - 0 1",
        "draw",
        25,
        "Держите шестую горизонталь до продвижения пешки.",
    ),
    (
        "Лусена: мост",
        "1K6/1P2k3/8/8/8/8/r7/3R4 w - - 0 1",
        "win",
        35,
        "Отрежьте короля и прикройтесь ладьёй от шахов.",
    ),
    (
        "Размен при лишней ладье",
        "3r2k1/5p1p/6p1/8/8/6P1/5P1P/3R1RK1 w - - 0 1",
        "win",
        30,
        "Рассчитайте размен активной ладьи противника.",
    ),
    (
        "Оппозиция в защите",
        "8/4k3/8/4K3/4P3/8/8/8 w - - 0 1",
        "draw",
        30,
        "Играйте чёрными и удерживайте поля перед пешкой.",
    ),
    (
        "Две связанные проходные",
        "8/8/5k2/PP6/8/8/6K1/8 w - - 0 1",
        "win",
        25,
        "Продвигайте пешки так, чтобы переднюю защищала задняя.",
    ),
    (
        "Мат двумя ладьями",
        "8/8/4k3/8/8/8/1RR5/6K1 w - - 0 1",
        "mate",
        10,
        "Поочерёдно отрезайте линии отступления.",
    ),
]


def seed(conn):
    for title, fen, goal, limit, hint in GYM:
        board = chess.Board(fen)
        side = "black" if title == "Оппозиция в защите" or not board.turn else "white"
        conn.execute(
            """INSERT INTO sparring_positions(title,kind,fen,side,bot_elo,goal,move_limit,hint)
                        SELECT ?,'endgame_gym',?,?,1500,?,?,? WHERE NOT EXISTS
                        (SELECT 1 FROM sparring_positions WHERE kind='endgame_gym' AND title=?)""",
            (title, fen, side, goal, limit, hint, title),
        )


def replay(game_id, ply, side, elo=1500):
    game = required("SELECT * FROM games WHERE id=?", (game_id,))
    board = chess.Board(game["start_fen"])
    with db() as conn:
        moves = conn.execute(
            "SELECT uci FROM moves WHERE game_id=? AND ply<=? ORDER BY ply",
            (game_id, ply),
        ).fetchall()
        if len(moves) != ply:
            raise ValueError("Некорректный полуход")
        for m in moves:
            board.push_uci(m[0])
        if board.is_game_over():
            raise ValueError("Партия уже завершена")
        return {
            "id": conn.execute(
                """INSERT INTO sparring_positions(title,kind,fen,side,bot_elo,goal,hint,game_id)
                VALUES(?,'replay',?,?,?,'win','Найдите способ реализовать перевес',?)""",
                (f"Партия №{game_id} · полуход {ply}", board.fen(), side, elo, game_id),
            ).lastrowid
        }


async def bot(board, pos):
    config = settings()
    async with scheduled_session(config,P1,path=config.sparring_engine_path or config.engine_path) as engine:
        return await engine.sparring_move(
            board, pos["bot_elo"], bool(config.sparring_engine_path)
        )


async def bot_with_status(board,pos,kind):
    if kind=="maia":
        from app.engine.maia_adapter import MaiaAdapter
        prediction=await MaiaAdapter(settings()).predict_human_moves(board)
        if prediction["available"]:
            return chess.Move.from_uci(prediction["best_move"]),None,"maia",prediction.get("reason")
        move,elo=await bot(board,pos)
        return move,elo,"stockfish",prediction["reason"]
    move,elo=await bot(board,pos)
    return move,elo,"stockfish",None


async def start(position_id,bot_kind="stockfish"):
    pos = required("SELECT * FROM sparring_positions WHERE id=?", (position_id,))
    board = chess.Board(pos["fen"])
    moves = []
    elo = None
    engine_used = bot_kind
    fallback_reason = None
    if board.is_game_over():
        raise ValueError("Позиция уже завершена")
    if bot_kind=="maia":
        from app.engine.maia_adapter import MaiaAdapter
        fallback_reason=MaiaAdapter(settings()).availability()
        if fallback_reason:
            engine_used="stockfish"
    if board.turn != (pos["side"] == "white"):
        move, elo, engine_used, fallback_reason = await bot_with_status(board,pos,bot_kind)
        board.push(move)
        moves.append(move.uci())
    run = uuid4().hex
    status = await assess(board, pos, 0)
    with db() as conn:
        conn.execute(
            "INSERT INTO sparring_runs(id,position_id,moves,status,bot_kind) VALUES(?,?,?,?,?)",
            (run, position_id, json.dumps(moves), status,bot_kind),
        )
    return dict(
        run_id=run, fen=board.fen(), ply=len(moves), status=status, effective_elo=elo,
        bot_kind=bot_kind,engine_used=engine_used,fallback_reason=fallback_reason
    )


async def assess(board, pos, moves):
    player = pos["side"] == "white"
    goal = pos["goal"]
    outcome = board.outcome(claim_draw=True)
    if goal == "practice":
        return "finished" if outcome or moves >= pos["move_limit"] else "playing"
    if outcome:
        success = (
            outcome.winner == player
            if goal != "draw"
            else outcome.winner in (None, player)
        )
        return "won" if success else "lost"
    if moves < pos["move_limit"]:
        return "playing"
    if goal == "mate":
        return "lost"
    config = settings()
    async with scheduled_session(config,P1) as engine:
        value = await engine.evaluate(board, config.deep_depth)
    score = value["cp"] * (1 if player else -1)
    return "won" if score >= (-50 if goal == "draw" else 300) else "lost"


async def play(position_id, body):
    pos = required("SELECT * FROM sparring_positions WHERE id=?", (position_id,))
    run = required(
        "SELECT * FROM sparring_runs WHERE id=? AND position_id=?",
        (body.run_id, position_id),
    )
    line = json.loads(run["moves"])
    if run["status"] != "playing" or len(line) != body.ply:
        raise ValueError("Попытка уже обновлена")
    board = chess.Board(pos["fen"])
    for m in line:
        board.push_uci(m)
    player = pos["side"] == "white"
    if board.turn != player:
        raise ValueError("Ход соперника")
    move = chess.Move.from_uci(body.move)
    if move not in board.legal_moves:
        raise ValueError("Нелегальный ход")
    board.push(move)
    line.append(body.move)
    count = (len(line) + int(chess.Board(pos["fen"]).turn == player)) // 2
    status = await assess(board, pos, 0)
    reply = None
    elo = None
    bot_kind=run["bot_kind"]
    engine_used=bot_kind
    fallback_reason=None
    if status == "playing":
        move, elo, engine_used, fallback_reason = await bot_with_status(board,pos,bot_kind)
        reply = move.uci()
        board.push(move)
        line.append(reply)
        status = await assess(board, pos, count)
    with db() as conn:
        changed = conn.execute(
            "UPDATE sparring_runs SET moves=?,status=? WHERE id=? AND moves=? AND status='playing'",
            (json.dumps(line), status, body.run_id, run["moves"]),
        ).rowcount
        if not changed:
            raise ValueError("Попытка уже обновлена")
        from app.services.skill_graph import record_sparring
        record_sparring(conn,pos,body.run_id,status)
        if status == "won":
            conn.execute(
                "UPDATE sparring_positions SET wins=wins+1 WHERE id=?", (position_id,)
            )
    return dict(
        run_id=body.run_id,
        fen=board.fen(),
        ply=len(line),
        reply=reply,
        status=status,
        effective_elo=elo,
        bot_kind=bot_kind,engine_used=engine_used,fallback_reason=fallback_reason,
    )


def tabiyas():
    from app.db.database import library_db

    with library_db() as conn:
        return [
            dict(r) for r in conn.execute("SELECT * FROM sparring_tabiyas ORDER BY id")
        ]


def prepare_tabiya(key, elo):
    template = next((p for p in tabiyas() if p["id"] == key), None)
    if not template:
        raise KeyError("Табия не найдена")
    hint = template["idea_md"] + " " + " ".join(json.loads(template["stop_rules_json"]))
    with db() as conn:
        return conn.execute(
            """INSERT INTO sparring_positions(title,kind,fen,side,bot_elo,goal,move_limit,hint)
            VALUES(?,'tabiya',?,?,?,'practice',18,?)""",
            (template["title"], template["fen"], template["side"], elo, hint),
        ).lastrowid


def save_game(run_id):
    from datetime import datetime, timezone
    import chess.pgn
    from app.services.pgn_importer import store_game

    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        run = conn.execute(
            """SELECT r.*,p.title,p.fen,p.side,p.bot_elo FROM sparring_runs r
            JOIN sparring_positions p ON p.id=r.position_id WHERE r.id=?""",
            (run_id,),
        ).fetchone()
        if run is None:
            raise KeyError("Спарринг не найден")
        if run["saved_game_id"]:
            return run["saved_game_id"]
        if run["status"] == "playing":
            raise ValueError("Завершите спарринг перед сохранением")
        cfg = settings()
        game = chess.pgn.Game()
        board = chess.Board(run["fen"])
        game.setup(board)
        now = datetime.now().astimezone()
        url = f"chesslab:sparring:{run_id}"
        human, bot_name = cfg.username or "Игрок", "Бот ChessLab"
        white, black = (
            (human, bot_name) if run["side"] == "white" else (bot_name, human)
        )
        game.headers.update(
            Event="Спарринг ChessLab",
            Opening=run["title"],
            Date=now.strftime("%Y.%m.%d"),
            UTCDate=now.astimezone(timezone.utc).strftime("%Y.%m.%d"),
            UTCTime=now.astimezone(timezone.utc).strftime("%H:%M:%S"),
            White=white,
            Black=black,
            Link=url,
        )
        node = game
        for uci in json.loads(run["moves"]):
            node = node.add_main_variation(board.push_uci(uci))
        game.headers["Result"] = board.result(claim_draw=True)
        game_id = store_game(conn, game, {"url": url, "rated": False}, return_id=True)
        conn.execute(
            "UPDATE sparring_runs SET saved_game_id=? WHERE id=?", (game_id, run_id)
        )
        return game_id
