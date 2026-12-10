"""Phase B analytical slices. Every function accepts the shared game selection."""

import json
from collections import Counter, defaultdict
from statistics import fmean

import chess

from app.db.database import db
from app.engine.scores import Mean
from app.services import analytics
from app.services.game_metrics import player_side


def _side(game, username, selected_side=""):
    if username:
        return player_side(game, username)
    return selected_side or "white"


def _result(game, side):
    if game["result"] == "1/2-1/2":
        return 0.5
    return float((game["result"], side) in {("1-0", "white"), ("0-1", "black")})


def _accuracy(rows, predicate=lambda row: True):
    values = [r["strict_accuracy"] for r in rows if r["cp_before"] is not None and predicate(r)]
    return round(fmean(values), 2) if values else None


def _records(conn, games, username, selected_side=""):
    own, opponents = [], []
    by_game = {}
    for game in games:
        side = _side(game, username, selected_side)
        current = []
        for row in conn.execute(
            """SELECT r.*,m.side,m.san,m.uci,m.fen,m.piece,m.phase,m.spent,m.clock
            FROM reviews r JOIN moves m USING(game_id,ply)
            WHERE r.game_id=? ORDER BY r.ply""",
            (game["id"],),
        ):
            item = dict(row)
            item["played"] = game["played"]
            (own if item["side"] == side else opponents).append(item)
            current.append(item)
        by_game[game["id"]] = (side, current)
    return own, opponents, by_game


def _radar(own, opponents, games, by_game):
    own_blunders = 100 * sum(r["label"] == "Зевок" for r in own) / len(own) if own else None
    opp_blunders = (
        100 * sum(r["label"] == "Зевок" for r in opponents) / len(opponents) if opponents else None
    )
    axes = [
        ("Объективная", lambda rows: _accuracy(rows)),
        ("Боевая", lambda rows: _accuracy(rows, lambda r: r["is_competitive"])),
        ("Top-1", lambda rows: round(100 * fmean([r["is_top1"] for r in rows]), 2) if rows else None),
        ("Критические", lambda rows: _accuracy(rows, lambda r: (r["critical_gap_cp"] or 0) >= 150)),
        ("Спокойные", lambda rows: _accuracy(rows, lambda r: r["critical_gap_cp"] is not None and r["critical_gap_cp"] < 50)),
        ("Добивание", lambda rows: _accuracy(rows, lambda r: r["cp_before"] * (1 if r["side"] == "white" else -1) > 300)),
        ("Практическая", lambda rows: round(fmean([r["accuracy"] for r in rows]), 2) if rows else None),
    ]
    result = [
        {"axis": name, "user": fn(own), "opponents": fn(opponents)}
        for name, fn in axes
    ]
    result.append({"axis": "Без зевков", "user": round(100 - own_blunders, 2) if own_blunders is not None else None, "opponents": round(100 - opp_blunders, 2) if opp_blunders is not None else None})
    return result


def overview(username, **selection):
    base = analytics.report(username, **selection)
    with db() as conn:
        games = analytics.selected_games(conn, username, **selection)
        own, opponents, by_game = _records(conn, games, username, selection.get("side", ""))
    score = 100 * fmean([_result(g, by_game[g["id"]][0]) for g in games]) if games else None
    critical = _accuracy(own, lambda r: (r["critical_gap_cp"] or 0) >= 150)
    calm = _accuracy(own, lambda r: r["critical_gap_cp"] is not None and r["critical_gap_cp"] < 50)
    levers = sorted(
        (
            {
                **c,
                "impact": round(c["count"] * (c["avg_win_loss"] or 0), 1),
            }
            for c in base["causes"]
        ),
        key=lambda c: -c["impact"],
    )[:3]
    return {
        **base,
        "practical_win_pct": round(score, 2) if score is not None else None,
        "critical_accuracy": critical,
        "calm_accuracy": calm,
        "radar": _radar(own, opponents, games, by_game),
        "growth_levers": levers,
        "blunders_per_game": round(sum(r["label"] == "Зевок" for r in own) / len(games), 2) if games else None,
    }


def _window(value):
    value = (value or "all").casefold()
    if value in ("all", "0", "всё", "все"):
        return {"days": 0, "last_n": None}
    if value.startswith("last"):
        return {"days": 0, "last_n": int(value.removeprefix("last").lstrip(":-"))}
    return {"days": int(value), "last_n": None}


def compare(username, window_a, window_b, **selection):
    periods = {}
    for key, window in (("a", window_a), ("b", window_b)):
        chosen = {**selection, "last_n": None, "days": 0, **_window(window)}
        periods[key] = overview(username, **chosen)
    metrics = [
        ("strict_accuracy", "Объективная точность"),
        ("combat_accuracy", "Боевая точность"),
        ("finishing_accuracy", "Чистота добивания"),
        ("practical_accuracy", "Практическая точность"),
        ("practical_win_pct", "Практическая Win%"),
        ("blunders_per_game", "Зевки на партию"),
        ("critical_accuracy", "Критическая точность"),
        ("calm_accuracy", "Спокойная точность"),
    ]
    diff = []
    for field, label in metrics:
        a, b = periods["a"].get(field), periods["b"].get(field)
        diff.append({"field": field, "label": label, "a": a, "b": b, "delta": round(b - a, 2) if a is not None and b is not None else None})
    radar = []
    opp = {r["axis"]: r for r in periods["b"]["radar"]}
    for row in periods["a"]["radar"]:
        other = opp.get(row["axis"], {})
        radar.append({"axis": row["axis"], "a": row["user"], "b": other.get("user"), "delta": round(other["user"] - row["user"], 2) if other.get("user") is not None and row["user"] is not None else None})
    causes_a = {(c["kind"], c["theme"]): c["count"] for c in periods["a"]["causes"]}
    causes_b = {(c["kind"], c["theme"]): c["count"] for c in periods["b"]["causes"]}
    motifs = [
        {"kind": key[0], "theme": key[1], "a": causes_a.get(key, 0), "b": causes_b.get(key, 0), "delta": causes_b.get(key, 0) - causes_a.get(key, 0)}
        for key in sorted(set(causes_a) | set(causes_b))
    ]
    return {
        "window_a": window_a,
        "window_b": window_b,
        "metrics": diff,
        "radar": radar,
        "motifs": motifs,
        "small_sample": periods["a"]["games"] < 20 or periods["b"]["games"] < 20,
        "games_a": periods["a"]["games"],
        "games_b": periods["b"]["games"],
    }


def heatmaps(username, mode, side, **selection):
    selection = {**selection, "side": side}
    cells = defaultdict(list)
    with db() as conn:
        games = analytics.selected_games(conn, username, **selection)
        own, _, _ = _records(conn, games, username, side)
    for row in own:
        if mode in ("bishop", "knight") and row["piece"] != {"bishop":"b","knight":"n"}[mode]:
            continue
        if mode == "blunders" and not (row["loss"] >= 10 or row["cpl_loss"] >= 150):
            continue
        square = row["uci"][:2]
        cells[square].append(row)
    result = []
    for square in chess.SQUARE_NAMES:
        values = cells.get(square, [])
        examples = sorted(values, key=lambda r: -r["cpl_loss"])[:3]
        for example in examples:
            try:
                board = chess.Board(example["fen"])
                example["best_san"] = board.san(chess.Move.from_uci(example["best"])) if example["best"] else "—"
            except ValueError:
                example["best_san"] = "—"
        result.append({
            "square": square,
            "count": len(values),
            "avg_accuracy": _accuracy(values),
            "avg_cpl_loss": round(fmean([r["cpl_loss"] for r in values]), 1) if values else None,
            "examples": [{k: r.get(k) for k in ("game_id", "ply", "fen", "san", "uci", "best", "best_san", "cpl_loss")} for r in examples],
        })
    return {"mode": mode, "side": side, "cells": result}


def opening_explorer(username, side, fen=chess.STARTING_FEN, **selection):
    board = chess.Board(fen)
    target = " ".join(board.fen().split()[:4])
    selection = {**selection, "side": side}
    branches = {}
    with db() as conn:
        games = analytics.selected_games(conn, username, **selection)
        for game in games:
            position = chess.Board(game["start_fen"])
            records = {r["ply"]: dict(r) for r in conn.execute("SELECT * FROM reviews WHERE game_id=?", (game["id"],))}
            for move_row in conn.execute("SELECT * FROM moves WHERE game_id=? ORDER BY ply", (game["id"],)):
                if " ".join(position.fen().split()[:4]) == target:
                    move = chess.Move.from_uci(move_row["uci"])
                    san = position.san(move)
                    branch = branches.setdefault(move.uci(), {"uci": move.uci(), "san": san, "game_ids": set(), "win": 0, "draw": 0, "loss": 0, "eval10": [], "competitive": [], "strict": []})
                    branch["game_ids"].add(game["id"])
                    result = _result(game, side)
                    branch["win" if result == 1 else "draw" if result == 0.5 else "loss"] += 1
                    review = records.get(move_row["ply"])
                    if review and review["cp_before"] is not None:
                        branch["strict"].append(review["strict_accuracy"])
                        if review["is_competitive"]:
                            branch["competitive"].append(review["strict_accuracy"])
                    tenth = records.get(20)
                    if tenth and tenth["cp"] is not None:
                        branch["eval10"].append(tenth["cp"] * (1 if side == "white" else -1))
                    break
                position.push_uci(move_row["uci"])
    moves = []
    for branch in branches.values():
        game_ids = branch.pop("game_ids")
        branch["games"] = len(game_ids)
        for field, output in (("eval10", "avg_eval_move10"), ("competitive", "competitive_acc"), ("strict", "strict_acc")):
            values = branch.pop(field)
            branch[output] = round(fmean(values), 1) if values else None
        moves.append(branch)
    return {"fen": board.fen(), "side": side, "moves": sorted(moves, key=lambda b: -b["games"])}


def structures(username, **selection):
    result = []
    with db() as conn:
        games = analytics.selected_games(conn, username, **selection)
        own, _, by_game = _records(conn, games, username, selection.get("side", ""))
        groups = defaultdict(list)
        for game in games:
            groups[game["pawn_structure"] or "Нестандартная / Прочее"].append(game)
        for name, items in groups.items():
            ids = {g["id"] for g in items}
            rows = [r for r in own if r["game_id"] in ids]
            result.append({
                "name": name,
                "games": len(items),
                "score_pct": round(100 * fmean([_result(g, by_game[g["id"]][0]) for g in items]), 1),
                "strict_acc": _accuracy(rows),
                "blunders_per_game": round(sum(r["label"] == "Зевок" for r in rows) / len(items), 2),
            })
    return sorted(result, key=lambda r: -r["games"])


def deep_patterns(username, **selection):
    base = analytics.report(username, **selection)
    with db() as conn:
        games = analytics.selected_games(conn, username, **selection)
        own, _, by_game = _records(conn, games, username, selection.get("side", ""))
    losses = [g for g in games if g["reviewed"] and (g["result"],by_game[g["id"]][0]) in {("0-1","white"),("1-0","black")}]
    stamina = defaultdict(list)
    for row in own:
        move_number = (row["ply"] + 1) // 2
        key = "1–10" if move_number <= 10 else "11–20" if move_number <= 20 else "21–30" if move_number <= 30 else "31–40" if move_number <= 40 else "40+"
        stamina[key].append(row)
    rolling = []
    ordered = sorted(games, key=lambda g: (g["played"], g["id"]))
    for index, game in enumerate(ordered):
        window = ordered[max(0, index - 19): index + 1]
        values = [_accuracy(by_game[g["id"]][1], lambda r, g=g: r["side"] == by_game[g["id"]][0]) for g in window]
        values = [v for v in values if v is not None]
        rolling.append({"game_id": game["id"], "played": game["played"], "value": round(fmean(values), 2) if values else None, "n": len(window)})
    king = defaultdict(list)
    opponents = defaultdict(list)
    for game in games:
        king[(game["castling_type"], bool(game["opposite_castling"]))].append(game)
        diff = game["elo_diff"]
        group = "Без рейтинга" if diff is None else "Слабее (−100+)" if diff <= -100 else "Сильнее (+100+)" if diff >= 100 else "Равные (±100)"
        opponents[group].append(game)
    def game_group(items):
        ids = {g["id"] for g in items}
        rows = [r for r in own if r["game_id"] in ids]
        return {"games": len(items), "score_pct": round(100 * fmean([_result(g, by_game[g["id"]][0]) for g in items]), 1), "strict_acc": _accuracy(rows)}
    return {
        "missed_motifs": [c for c in base["causes"] if c["kind"] == "missed_motifs"],
        "allowed_motifs": [c for c in base["causes"] if c["kind"] == "allowed_motifs"],
        "loss_autopsy": dict(Counter(g["loss_autopsy_category"] or "unclassified" for g in losses)),
        "autopsy_examples": {category: [g["id"] for g in losses if (g["loss_autopsy_category"] or "unclassified")==category][:5] for category in {g["loss_autopsy_category"] or "unclassified" for g in losses}},
        "stamina_curve": [{"name": key, "n": len(stamina[key]), "value": _accuracy(stamina[key])} for key in ("1–10", "11–20", "21–30", "31–40", "40+")],
        "time_scatter": [{"spent_sec": r["spent"], "cpl_loss": r["cpl_loss"], "is_critical": (r["critical_gap_cp"] or 0) >= 150, "game_id": r["game_id"], "ply": r["ply"]} for r in own if r["spent"] is not None],
        "rolling_trend": rolling,
        "king_safety": [{"castling_type": key[0], "opposite_castling": key[1], **game_group(items)} for key, items in king.items()],
        "opponent_groups": [{"name": key, **game_group(items)} for key, items in opponents.items()],
    }


def phase_b_context(username, selection):
    """Compact but complete export of every new Phase B analytical module."""
    selected = dict(selection)
    without_side = {k: v for k, v in selected.items() if k != "side"}
    explorer_side = selected.get("side") or "white"
    return {
        "overview": overview(username, **selected),
        "structures": structures(username, **selected),
        "deep_patterns": deep_patterns(username, **selected),
        "heatmaps": {
            mode: [c for c in heatmaps(username, mode, explorer_side, **without_side)["cells"] if c["count"]]
            for mode in ("blunders", "bishop", "knight")
        },
        "opening_explorer": opening_explorer(username, explorer_side, **without_side),
        "period_compare": compare(username, "90", "30", **selected),
    }
