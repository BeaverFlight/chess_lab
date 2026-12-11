import json
from uuid import uuid4

import chess

from app.config import settings
from app.db.database import db, drill_db
from app.engine.uci_manager import UciEngine
from app.engine.scheduler import engine_session as scheduled_session, P1
from app.services.sparring import bot
from app.services.training import record_progress

RUNS = {}


def lessons():
    with drill_db() as conn:
        items = [dict(row) for row in conn.execute("SELECT * FROM endgame_lessons ORDER BY tier,id")]
    with db() as conn:
        for item in items:
            progress = conn.execute(
                "SELECT wins,attempts,status FROM library_progress WHERE item_type='endgame' AND item_id=?",
                (item["id"],),
            ).fetchone()
            item.update(dict(progress) if progress else {"wins": 0, "attempts": 0, "status": "new"})
    return items


def lesson(lesson_id):
    with drill_db() as conn:
        row = conn.execute("SELECT * FROM endgame_lessons WHERE id=?", (lesson_id,)).fetchone()
    if not row:
        raise KeyError("Урок эндшпиля не найден")
    return dict(row)


async def start(lesson_id):
    item = lesson(lesson_id)
    board = chess.Board(item["fen"])
    if board.is_game_over():
        raise ValueError("Позиция уже завершена")
    moves = []
    effective_elo = None
    player = item["side"] == "white"
    if board.turn != player:
        move, effective_elo = await bot(board, {"bot_elo": 1500})
        board.push(move)
        moves.append(move.uci())
    run_id = uuid4().hex
    RUNS[run_id] = {
        "lesson": item,
        "moves": moves,
        "status": "playing",
        "player_moves": 0,
        "advantage_streak": 0,
    }
    return {
        "run_id": run_id,
        "fen": board.fen(),
        "ply": len(moves),
        "status": "playing",
        "effective_elo": effective_elo,
        "advantage_streak": 0,
    }


async def _evaluate(board, player):
    config = settings()
    async with scheduled_session(config,P1) as engine:
        value = await engine.evaluate(board, config.quick_depth)
    return value["cp"] * (1 if player else -1)


async def _assess(run, board, completed_move=True):
    item = run["lesson"]
    player = item["side"] == "white"
    outcome = board.outcome(claim_draw=True)
    if outcome:
        if item["goal"] == "draw":
            return "won" if outcome.winner in (None, player) else "lost"
        return "won" if outcome.winner == player else "lost"
    if completed_move and item["goal"] == "win":
        cp = await _evaluate(board, player)
        run["advantage_streak"] = run["advantage_streak"] + 1 if cp >= 400 else 0
        if run["advantage_streak"] >= 5:
            return "won"
    if completed_move and run["player_moves"] >= item["move_limit"]:
        return "lost"
    return "playing"


async def play(lesson_id, run_id, ply, uci):
    run = RUNS.get(run_id)
    if not run or run["lesson"]["id"] != lesson_id:
        raise KeyError("Сессия эндшпиля не найдена")
    if run["status"] != "playing" or len(run["moves"]) != ply:
        raise ValueError("Попытка уже обновлена")
    original = run
    run = {**original, "moves": list(original["moves"])}
    item = run["lesson"]
    board = chess.Board(item["fen"])
    for move in run["moves"]:
        board.push_uci(move)
    player = item["side"] == "white"
    if board.turn != player:
        raise ValueError("Ход соперника")
    move = chess.Move.from_uci(uci)
    if move not in board.legal_moves:
        raise ValueError("Нелегальный ход")
    board.push(move)
    run["moves"].append(uci)
    run["player_moves"] += 1
    status = await _assess(run, board, False)
    reply = None
    effective_elo = None
    if status == "playing":
        reply_move, effective_elo = await bot(board, {"bot_elo": 1500})
        reply = reply_move.uci()
        board.push(reply_move)
        run["moves"].append(reply)
        status = await _assess(run, board)
    if RUNS.get(run_id) is not original:
        raise ValueError("Попытка уже обновлена")
    run["status"] = status
    if status == "won":
        record_progress("endgame", lesson_id, True,evidence=item)
    elif status == "lost":
        record_progress("endgame", lesson_id, False,evidence=item)
    RUNS[run_id] = run
    return {
        "run_id": run_id,
        "fen": board.fen(),
        "ply": len(run["moves"]),
        "reply": reply,
        "status": status,
        "effective_elo": effective_elo,
        "advantage_streak": run["advantage_streak"],
        "ideal_plan_md": item["ideal_plan_md"] if status != "playing" else None,
    }
