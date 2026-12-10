import asyncio
import hashlib
import json
import math

import chess

from app.db.database import db, one, required, rows
from app.engine.motif_detector import causes, detect


def win_percent(cp):
    return 100 / (1 + math.exp(-0.00368208 * max(-10000, min(10000, cp))))


def metrics(before, after, white):
    loss = max(0, (win_percent(before) - win_percent(after)) * (1 if white else -1))
    accuracy = max(0, min(100, 103.1668 * math.exp(-0.04354 * loss) - 3.1668))
    label = (
        "Зевок" if loss >= 20 else "Ошибка" if loss >= 10 else "Неточность" if loss >= 5 else "Точно"
    )
    return loss, accuracy, label


def mover_mate(score, white):
    mate = score["mate"]
    if mate is None:
        return None
    if mate == 0:
        return 0 if score["cp"] * (1 if white else -1) > 0 else -0.5
    return mate * (1 if white else -1)


def grade(before, after, white, played):
    sign = 1 if white else -1
    clamp = lambda cp: max(-1500, min(1500, cp))
    cpl = max(0, sign * (clamp(before["cp"]) - clamp(after["cp"])))
    old, new = mover_mate(before, white), mover_mate(after, white)
    lost_mate = old is not None and old > 0 and (new is None or new < 0)
    slower = old in (1, 2) and new is not None and new >= 5
    if lost_mate and old <= 5:
        cpl = max(cpl, 350)
    if slower:
        cpl = max(cpl, 150)
    if (old is None or old >= 0) and new is not None and new < 0:
        cpl = 1000
    best = before["pv"][:1] == [played]
    top = best or (cpl <= 10 and not (old in (1, 2) and (lost_mate or new > old)))
    competitive = before["mate"] is None and abs(before["cp"]) <= 400
    loss, practical, label = metrics(before["cp"], after["cp"], white)
    if best:
        loss, practical, label = 0, 100, "Точно"
    if lost_mate and old <= 3:
        label = "Упущенный мат"
    elif not competitive and before["cp"] * sign > 300 and loss < 5 and cpl >= 250:
        label = "Нечёткое добивание"
    elif not top and label == "Точно" and cpl >= 100:
        label = "Ошибка" if cpl >= 150 else "Неточность"
    return dict(
        cpl_loss=cpl,
        strict_accuracy=100.0 if top else 100 * math.exp(-0.0045 * min(cpl, 1000)),
        is_competitive=int(competitive),
        is_top1=int(top),
        loss=loss,
        accuracy=practical,
        label=label,
    )


async def cached(engine, board, depth, multipv=1, observe=None, time_limit=0):
    # Positions with identical pieces can have different repetition histories.
    history = board.copy()
    reversible = []
    while history.move_stack:
        last = history.pop()
        if history.is_irreversible(last):
            break
        reversible.append(last.uci())
    # Fullmove numbers do not affect play. Keep the halfmove counter when the
    # search can encounter a draw claim, including FENs imported midgame.
    fen_key = board.fen() if reversible else " ".join(board.fen().split()[:4])
    draw_clock = board.halfmove_clock if board.halfmove_clock + depth >= 100 else None
    key = hashlib.sha256(
        json.dumps([engine.identity, depth, multipv, fen_key, draw_clock, reversible]).encode()
    ).hexdigest()
    hit = one("SELECT value FROM eval_cache WHERE key=?", (key,))
    if hit:
        value = json.loads(hit["value"])
        if observe:
            observe({"source": "cache", "depth": value.get("depth")})
        return value
    if observe:
        observe({"source": "terminal" if board.is_game_over() else "engine"})
        # Hard watchdog: allow the UCI soft limit to finish normally first.
        try:
            result = await asyncio.wait_for(
                engine.evaluate(board, depth, multipv, observe=observe, time_limit=time_limit),
                (time_limit + 30) if time_limit else 300,
            )
        except TimeoutError as exc:
            raise TimeoutError(f"UCI не завершил поиск (глубина {depth})") from exc
        observe({"depth": result.get("depth")})
    elif time_limit:
        result = await engine.evaluate(board, depth, multipv, time_limit=time_limit)
    else:
        result = await engine.evaluate(board, depth, multipv)
    # Never reuse a search cut short by a time limit as a full-depth result.
    if result.get("depth", 0) >= depth and all(
        line.get("depth", 0) >= depth for line in result.get("top_lines", [])
    ):
        with db() as conn:
            conn.execute("INSERT OR REPLACE INTO eval_cache VALUES(?,?)", (key, json.dumps(result)))
    return result


async def review(game_id, engine, config, progress=None):
    game = required("SELECT * FROM games WHERE id=?", (game_id,))
    board = chess.Board(game["start_fen"])
    moves = rows("SELECT * FROM moves WHERE game_id=? ORDER BY ply", (game_id,))
    output = []
    if not moves:
        raise ValueError("В партии нет ходов")

    def update(**values):
        if progress:
            progress(values)

    async def search(board, depth, multipv, phase):
        update(phase=phase, target_depth=depth, multipv=multipv, search={})
        def observe(values):
            if progress:
                progress({"search_update": values})
        result = await cached(engine, board, depth, multipv, observe if progress else None,
                              getattr(config, "position_time_limit", 0))
        if result.get("depth", 0) < depth or any(
            line.get("depth", 0) < depth for line in result.get("top_lines", [])
        ):
            update(truncated_search=True)
        return result

    update(phase="prepare", total_plies=len(moves), done_plies=0)
    for row in moves:
        move = chess.Move.from_uci(row["uci"])
        update(ply=row["ply"], san=board.san(move))
        before = await search(board, config.quick_depth, 1, "quick_before")
        motifs = detect(board, move)
        white = board.turn
        board.push(move)
        after = await search(board, config.quick_depth, 1, "quick_after")
        first = grade(before, after, white, move.uci())
        if (
            first["loss"] >= 5
            or first["cpl_loss"] >= 70
            or row["user_comment"]
            or row["psych_tags"] != "[]"
        ):
            board.pop()
            deep_before = await search(board, config.deep_depth, config.multipv, "deep_before")
            board.push(move)
            deep_after = await search(board, config.deep_depth, config.multipv, "deep_after")
            # A timed-out refinement must not replace a deeper first-pass score.
            if (deep_before["depth"] >= before["depth"] and
                    deep_after["depth"] >= after["depth"]):
                before, after = deep_before, deep_after
        update(phase="classify")
        result = grade(before, after, white, move.uci())
        board.pop()
        allowed, missed, bad = causes(board, move, before, after, result)
        board.push(move)
        output.append(
            dict(
                allowed_motifs=json.dumps(allowed),
                missed_motifs=json.dumps(missed),
                is_bad_exchange=int(bad),
                game_id=game_id,
                ply=row["ply"],
                cp=after["cp"],
                mate=after["mate"],
                cp_before=before["cp"],
                mate_before=before["mate"],
                best=next(iter(before["pv"]), None),
                pv=json.dumps(before["pv"]),
                refutation_pv=json.dumps(after["pv"]),
                top_lines=json.dumps(before["top_lines"]),
                motifs=json.dumps(motifs),
                **result,
            )
        )
        update(done_plies=len(output))
    update(phase="save")
    with db() as conn:
        columns = list(output[0])
        conn.executemany(
            f"INSERT OR REPLACE INTO reviews({','.join(columns)}) VALUES({','.join(':' + c for c in columns)})",
            output,
        )
        percentages = [win_percent(r[k]) for r in output for k in ("cp_before", "cp")]
        peak, low = max(percentages), min(percentages)
        blown = (peak >= 80 and game["result"] in ("0-1", "1/2-1/2")) or (
            low <= 20 and game["result"] in ("1-0", "1/2-1/2")
        )
        conn.execute(
            "UPDATE games SET reviewed=1,peak_win_pct=?,min_win_pct=?,blown_win=? WHERE id=?",
            (peak, low, blown, game_id),
        )
