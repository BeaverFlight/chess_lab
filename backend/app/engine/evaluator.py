import json
import math

import chess

from app.db.database import db, required, rows
from app.engine.eval_cache import ReviewCache, cached, completed_depth
from app.engine.convergence import deeper_reason
from app.engine.profiles import analysis_budget
from app.engine.motif_detector import causes, critical_gap_cp, detect
from app.services.game_metrics import derived_game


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


async def review(game_id, engine, config, progress=None):
    mode = getattr(config,'analysis_mode',None) or 'legacy'
    diagnostic = getattr(config,'diagnostic_filter',None) or {}
    quick,deep,pv1,pv2 = analysis_budget(config)
    game = required("SELECT * FROM games WHERE id=?", (game_id,))
    board = chess.Board(game["start_fen"])
    moves = rows("SELECT * FROM moves WHERE game_id=? ORDER BY ply", (game_id,))
    output = []
    local_cache = ReviewCache(legacy_enabled=getattr(config, "legacy_cache_enabled", True),
                              retry_limit=getattr(config, "position_retry_limit", 1))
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
                              getattr(config, "position_time_limit", 0), local=local_cache, strict_depth=mode != 'legacy',
                              origin="adaptive" if mode=="adaptive" else None)
        needed = 0 if board.is_game_over() else min(multipv, board.legal_moves.count())
        if completed_depth(result, needed) < depth:
            update(truncated_search=True)
        return result

    update(phase="prepare", total_plies=len(moves), done_plies=0)
    for row in moves:
        move = chess.Move.from_uci(row["uci"])
        update(ply=row["ply"], san=board.san(move), refinement_reason=None)
        before = await search(board, quick, pv1, "quick_before")
        legal_count = board.legal_moves.count()
        motifs = detect(board, move)
        white = board.turn
        board.push(move)
        after = await search(board, quick, pv1, "quick_after")
        if mode != "legacy" and (before.get("snapshot_complete") is False or after.get("snapshot_complete") is False):
            raise ValueError("Нет завершённой итерации MultiPV. Увеличьте лимит поиска.")
        if mode != "legacy" and before["depth"] != after["depth"]:
            # A soft time limit may finish different iterations. Compare the pair at
            # the last common attainable depth, not a deep score with a shallow one.
            common = min(before["depth"],after["depth"])
            if common < 1:
                raise ValueError("Не получена завершённая оценка позиции")
            if before["depth"] != common:
                board.pop()
                before = await search(board,common,pv1,"quick_before")
                board.push(move)
            if after["depth"] != common:
                after = await search(board,common,pv1,"quick_after")
            if (before["depth"] != after["depth"] or before.get("snapshot_complete") is False
                    or after.get("snapshot_complete") is False):
                raise ValueError("Не удалось получить сопоставимые глубины. Увеличьте лимит поиска.")
        first = grade(before, after, white, move.uci())
        jump = first["loss"] >= 5 or first["cpl_loss"] >= 80
        tactical = jump or before["mate"] is not None or after["mate"] is not None
        selected = bool(diagnostic) and all(str(row.get({"target_piece":"piece","target_phase":"phase"}[k],"")).lower() == v.lower()
            for k,v in diagnostic.items() if k in ("target_piece","target_phase") and v)
        reason = None
        if mode == "adaptive":
            thresholds = (config.adaptive_volatility_cp,config.adaptive_gap_cp,config.adaptive_recent_depths)
            reason = ("score_jump" if jump else
                      deeper_reason(before,*thresholds) or deeper_reason(after,*thresholds))
        elif mode == "diagnostic":
            reason = "diagnostic" if selected else "score_jump" if tactical else None
        elif mode in ("legacy","standard"):
            reason = ("all" if getattr(config,"refine_all",False) else
                      "score_jump" if jump else "mate" if tactical else None)
        if deep > quick and reason:
            update(refinement_reason=reason)
            board.pop()
            deep_before = await search(board, deep, pv2, "deep_before")
            board.push(move)
            deep_after = await search(board, deep, pv2, "deep_after")
            # A timed-out refinement must not replace a deeper first-pass score.
            if (deep_before.get("snapshot_complete") is not False and
                    deep_after.get("snapshot_complete") is not False and
                    deep_before["depth"] >= before["depth"] and
                    deep_after["depth"] >= after["depth"] and
                    (mode == "legacy" or deep_before["depth"] == deep_after["depth"])):
                before, after = deep_before, deep_after
        update(phase="classify")
        result = grade(before, after, white, move.uci())
        board.pop()
        allowed, missed, bad = causes(
            board,
            move,
            before,
            after,
            {**result, "critical_gap_cp": critical_gap_cp(before, legal_count) or 0},
        )
        board.push(move)
        output.append(
            dict(
                iterations_json=json.dumps(before.get('iterations',[])),
                stability_json=json.dumps(before.get('stability',{})),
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
                critical_gap_cp=critical_gap_cp(before, legal_count),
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
        conn.execute("UPDATE games SET reviewed=1 WHERE id=?", (game_id,))
        derived_game(conn, game_id, config.username)
