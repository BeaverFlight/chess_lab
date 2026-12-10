import hashlib
import json
import math

import chess

from app.db.database import db, one, required, rows
from app.engine.motif_detector import detect


def win_percent(cp):
    return 100 / (1 + math.exp(-0.00368208 * max(-10000, min(10000, cp))))


def metrics(before, after, white):
    loss = max(0, (win_percent(before) - win_percent(after)) * (1 if white else -1))
    accuracy = max(0, min(100, 103.1668 * math.exp(-0.04354 * loss) - 3.1668))
    label = (
        "Зевок" if loss >= 20 else "Ошибка" if loss >= 10 else "Неточность" if loss >= 5 else "Точно"
    )
    return loss, accuracy, label


async def cached(engine, board, depth):
    # Positions with identical pieces can have different repetition histories.
    history = board.copy()
    reversible = []
    while history.move_stack:
        last = history.pop()
        if history.is_irreversible(last):
            break
        reversible.append(last.uci())
    key = hashlib.sha256(
        json.dumps([engine.identity, depth, board.fen(), reversible]).encode()
    ).hexdigest()
    hit = one("SELECT value FROM eval_cache WHERE key=?", (key,))
    if hit:
        return json.loads(hit["value"])
    result = await engine.evaluate(board, depth)
    with db() as conn:
        conn.execute("INSERT OR REPLACE INTO eval_cache VALUES(?,?)", (key, json.dumps(result)))
    return result


async def review(game_id, engine, config):
    game = required("SELECT * FROM games WHERE id=?", (game_id,))
    board = chess.Board(game["start_fen"])
    moves = rows("SELECT * FROM moves WHERE game_id=? ORDER BY ply", (game_id,))
    output = []
    for row in moves:
        move = chess.Move.from_uci(row["uci"])
        before = await cached(engine, board, config.quick_depth)
        motifs = detect(board, move)
        white = board.turn
        board.push(move)
        after = await cached(engine, board, config.quick_depth)
        if metrics(before["cp"], after["cp"], white)[0] >= 5:
            board.pop()
            before = await cached(engine, board, config.deep_depth)
            board.push(move)
            after = await cached(engine, board, config.deep_depth)
        loss, accuracy, label = metrics(before["cp"], after["cp"], white)
        if before["pv"][:1] == [move.uci()]:
            loss, accuracy, label = 0, 100, "Точно"
        output.append(
            (
                game_id,
                row["ply"],
                after["cp"],
                after["mate"],
                next(iter(before["pv"]), None),
                json.dumps(before["pv"]),
                loss,
                accuracy,
                label,
                json.dumps(motifs, ensure_ascii=False),
            )
        )
    with db() as conn:
        conn.executemany("INSERT OR REPLACE INTO reviews VALUES(?,?,?,?,?,?,?,?,?,?)", output)
        conn.execute("UPDATE games SET reviewed=1 WHERE id=?", (game_id,))
