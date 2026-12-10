import json

import chess

from app.config import settings
from app.db.database import drill_db, db, library_db
from app.engine.uci_manager import UciEngine
from app.services.training import record_progress


def save_score(body):
    with db() as conn:
        score_id = conn.execute(
            "INSERT INTO vision_scores(mode,score,accuracy,duration) VALUES(?,?,?,?)",
            (body.mode, body.score, body.accuracy, body.duration),
        ).lastrowid
    return {"id": score_id, "saved": True}


def scores(mode="coordinates"):
    with db() as conn:
        return [
            dict(row)
            for row in conn.execute(
                "SELECT * FROM vision_scores WHERE mode=? ORDER BY created DESC LIMIT 30",
                (mode,),
            )
        ]


def evaluation_list():
    with library_db() as conn:
        return [
            dict(row)
            for row in conn.execute(
                "SELECT id,fen,side,source FROM evaluation_drills ORDER BY RANDOM() LIMIT 30"
            )
        ]


async def evaluation_attempt(drill_id, estimate, factors, plan):
    with library_db() as conn:
        row = conn.execute("SELECT * FROM evaluation_drills WHERE id=?", (drill_id,)).fetchone()
    if not row:
        raise KeyError("Позиция оценки не найдена")
    config = settings()
    board = chess.Board(row["fen"])
    async with UciEngine.open(config.engine_path, config.threads, config.hash_mb) as engine:
        value = await engine.evaluate(board, config.quick_depth)
    cp = value["cp"]
    actual = "white" if cp >= 100 else "black" if cp <= -100 else "equal"
    expected_factors = json.loads(row["factors_json"])
    correct = estimate == actual and bool(set(factors) & set(expected_factors))
    record_progress("evaluation", drill_id, correct)
    return {
        "correct": correct,
        "estimate_correct": estimate == actual,
        "actual": actual,
        "cp": cp,
        "mate": value["mate"],
        "best_line": value["san"],
        "plan": plan,
        "expected_factors": expected_factors,
        "explanation": row["explanation"],
    }


async def exchange_evaluation(drill_id):
    with drill_db() as conn:
        row = conn.execute("SELECT * FROM exchange_drills WHERE id=?", (drill_id,)).fetchone()
    if not row:
        raise KeyError("Карточка размена не найдена")
    moves = {
        "candidate": row["candidate_move_uci"],
        "best": json.loads(row["best_moves_uci"])[0],
    }
    config = settings()
    result = {}
    async with UciEngine.open(config.engine_path, config.threads, config.hash_mb) as engine:
        for label, uci in moves.items():
            board = chess.Board(row["fen"])
            move = chess.Move.from_uci(uci)
            if move not in board.legal_moves:
                raise ValueError("Нелегальный ход в карточке")
            board.push(move)
            value = await engine.evaluate(board, config.quick_depth)
            result[label] = {"move": uci, "cp": value["cp"], "mate": value["mate"], "line": value["san"]}
    return result
