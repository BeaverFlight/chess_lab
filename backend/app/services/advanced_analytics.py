"""Phase B aggregates built exclusively from imported, real user games."""

import json
import math
from collections import Counter, defaultdict
from datetime import date, timedelta

import chess

from app.services.analytics import selected_games
from app.services.game_metrics import player_side
from app.services.workspace import PATTERNS
from app.db.database import rows


STRUCTURES = (
    "Закрытый центр (КИЗ)",
    "Французская цепочка",
    "Карлсбад",
    "Открытая Сицилианская",
    "Шотландский центр",
    "Изолированная ферзевая пешка (ваша)",
    "Изолированная ферзевая пешка (соперника)",
    "Симметричный центр",
    "Нестандартная / Прочее",
)
SESSION_PATTERN = {
    "opening": "Дебютные провалы",
    "pawn_endgame": "Пешечные эндшпили",
    "rook_endgame": "Ладейные эндшпили",
    "queen_endgame": "Ферзевые эндшпили",
    "bishop_endgame": "Слоновые эндшпили",
    "knight_endgame": "Коневые эндшпили",
    "opposite_bishops": "Разноцветные слоны",
    "hanging_piece": "Подвисание фигур",
    "material_advantage": "Плохая реализация перевеса",
    "conversion": "Неоказание сопротивления в проигранной позиции",
    "overpressing": "Слишком агрессивная игра в худшей",
    "passive_defense": "Пассивность в хорошей позиции",
    "attack_ignoring_threats": "Угрозы соперника",
    "discovered_attack": "Вскрытое нападение",
    "bad_exchange": "Плохой размен",
    "defensive_move": "Пропуск защитного хода",
}


def _selection(username, filters):
    return selected_games(filters, username), player_side


def _mean(values):
    return round(sum(values) / len(values), 2) if values else 0.0


def _std(values):
    return math.sqrt(_mean([(v - _mean(values)) ** 2 for v in values])) if values else 0


def _game_records(games):
    ids = [g["id"] for g in games]
    if not ids:
        return {}
    q = ",".join("?" for _ in ids)
    data = rows(
        f"""SELECT m.*,r.cp,r.mate,r.cpl_loss,r.strict_accuracy,r.loss,r.label,
            r.allowed_motifs,r.missed_motifs,r.is_top1,r.is_competitive,
            r.critical_gap_cp,r.top_lines,r.refutation_pv,r.best,r.pv
            FROM moves m JOIN reviews r USING(game_id,ply)
            WHERE m.game_id IN ({q}) ORDER BY m.game_id,m.ply""", ids
    )
    out = defaultdict(list)
    for r in data:
        out[r["game_id"]].append(r)
    return dict(out)


def overview(username, **selection):
    games, _ = _selection(username, selection)
    records = _game_records(games)
    axes = (
        ("Атака", ("Вилка", "Связка", "Вскрытое нападение")),
        ("Защита", ("Защитный ход",)),
        ("Тактическая бдительность", ("Висящая фигура", "Допущенная вилка")),
        ("Дебют", ()),
        ("Миттельшпиль", ()),
        ("Эндшпиль", ()),
        ("Цейтнот", ()),
        ("Точность", ()),
    )
    radar = []
    for name, tags in axes:
        hits = own = opponent = 0
        scores = []
        opponent_scores = []
        for g in games:
            side = player_side(g, username)
            for r in records.get(g["id"], []):
                mine = r["side"] == side
                if name in ("Дебют", "Миттельшпиль", "Эндшпиль") and r["phase"] != {
                    "Дебют": "Дебют", "Миттельшпиль": "Миттельшпиль", "Эндшпиль": "Эндшпиль"
                }[name]:
                    continue
                if name == "Точность":
                    (scores if mine else opponent_scores).append(r["strict_accuracy"])
                    continue
                if name == "Цейтнот":
                    if mine and r["clock"] is not None and r["clock"] < 60:
                        scores.append(r["strict_accuracy"])
                    continue
                motifs = json.loads(r["allowed_motifs"] or "[]") + json.loads(r["missed_motifs"] or "[]")
                hit = any(tag in motifs for tag in tags)
                if hit:
                    hits += 1
                    if mine:
                        own += 1
                    else:
                        opponent += 1
        if name == "Точность":
            user_value, opponent_value = _mean(scores), _mean(opponent_scores)
        elif name == "Цейтнот":
            user_value, opponent_value = _mean(scores), 0
        else:
            user_value = round(max(0, 100 - 8 * own))
            opponent_value = round(max(0, 100 - 8 * opponent))
        radar.append({"axis": name, "user": user_value, "opponent": opponent_value, "events": hits})

    losses = [g for g in games if (g["result"].split("-")[0] if player_side(g, username) == "white" else g["result"].split("-")[-1]) == "0"]
    autopsy = Counter(g["loss_autopsy_category"] or "positional_outplay" for g in losses)
    return {"games": len(games), "radar": radar, "loss_autopsy": [
        {"category": k, "count": v, "percent": round(100 * v / len(losses), 1) if losses else 0}
        for k, v in sorted(autopsy.items())
    ]}


def _window_games(username, window, selection):
    # A window is inclusive of today. Numeric windows are durations in days;
    # YYYY-MM is a calendar month; YYYY-MM-DD..YYYY-MM-DD is a custom range.
    today = date.today()
    if ".." in window:
        first, last = window.split("..", 1)
        start, end = date.fromisoformat(first), date.fromisoformat(last)
    elif len(window) == 7 and window[4] == "-":
        start = date.fromisoformat(window + "-01")
        end = date(start.year + (start.month == 12), start.month % 12 + 1, 1) - timedelta(days=1)
    else:
        days = int(window)
        if days <= 0:
            raise ValueError("Период должен быть положительным")
        start, end = today - timedelta(days=days - 1), today
    scope = dict(selection)
    scope.pop("last", None)
    scope["from"] = start.isoformat()
    scope["to"] = end.isoformat()
    games = selected_games(scope, username)
    return games, _game_records(games), start, end


def _period_stats(games, records, username):
    own = [r for g in games for r in records.get(g["id"], []) if r["side"] == player_side(g, username)]
    blunders = [r for r in own if r["label"] in ("Ошибка", "Зевок")]
    wins = sum((g["result"] == "1-0" if player_side(g, username) == "white" else g["result"] == "0-1") for g in games)
    return {
        "games": len(games),
        "win_rate": round(100 * wins / len(games), 1) if games else 0,
        "accuracy": _mean([r["strict_accuracy"] for r in own]),
        "cpl": _mean([r["cpl_loss"] for r in own]),
        "win_loss": _mean([r["loss"] for r in own]),
        "blunders_per_game": round(len(blunders) / len(games), 2) if games else 0,
        "time_scramble_accuracy": _mean([r["strict_accuracy"] for r in own if r["clock"] is not None and r["clock"] < 60]),
    }


def _delta(a, b, inverse=False):
    delta = b - a
    good = delta < 0 if inverse else delta > 0
    return {"from": a, "to": b, "delta": round(delta, 2), "improved": good}


def compare(username, window_a, window_b, **selection):
    a, ar, a_start, a_end = _window_games(username, window_a, selection)
    b, br, b_start, b_end = _window_games(username, window_b, selection)
    first, second = _period_stats(a, ar, username), _period_stats(b, br, username)
    metrics = {
        "accuracy": _delta(first["accuracy"], second["accuracy"]),
        "cpl": _delta(first["cpl"], second["cpl"], True),
        "win_loss": _delta(first["win_loss"], second["win_loss"], True),
        "blunders_per_game": _delta(first["blunders_per_game"], second["blunders_per_game"], True),
        "win_rate": _delta(first["win_rate"], second["win_rate"]),
    }
    for key in ("accuracy", "cpl", "win_loss", "blunders_per_game"):
        metrics[key]["time_scatter"] = {
            "a": [{"clock": r["clock"], "value": r["strict_accuracy"] if key != "cpl" else r["cpl_loss"]}
                  for g in a for r in ar.get(g["id"], []) if r["clock"] is not None and r["side"] == player_side(g, username)],
            "b": [{"clock": r["clock"], "value": r["strict_accuracy"] if key != "cpl" else r["cpl_loss"]}
                  for g in b for r in br.get(g["id"], []) if r["clock"] is not None and r["side"] == player_side(g, username)],
        }
    return {"a": {"start": str(a_start), "end": str(a_end), **first},
            "b": {"start": str(b_start), "end": str(b_end), **second}, "metrics": metrics}


def heatmaps(username, mode, side, **selection):
    games = selected_games(selection, username)
    records = _game_records(games)
    cells = {chess.square_name(s): {"square": chess.square_name(s), "count": 0,
                                     "average_loss": 0, "examples": []} for s in chess.SQUARES}
    for g in games:
        for r in records.get(g["id"], []):
            if r["side"] != side:
                continue
            board = chess.Board(r["fen"])
            move = chess.Move.from_uci(r["uci"])
            if mode == "blunders" and r["cpl_loss"] < 100:
                continue
            if mode == "bishop" and board.piece_type_at(move.from_square) != chess.BISHOP:
                continue
            if mode == "knight" and board.piece_type_at(move.from_square) != chess.KNIGHT:
                continue
            if mode != "blunders" and r["cpl_loss"] < 50:
                continue
            for square in ((move.from_square, move.to_square) if mode != "blunders" else (move.to_square,)):
                cell = cells[chess.square_name(square)]
                cell["count"] += 1
                cell["average_loss"] += r["cpl_loss"]
                if len(cell["examples"]) < 3:
                    cell["examples"].append({"game_id": g["id"], "ply": r["ply"],
                        "fen": r["fen"], "san": r["san"], "uci": r["uci"],
                        "best": r["best"], "best_san": board.san(chess.Move.from_uci(r["best"])) if r["best"] else None,
                        "cpl_loss": r["cpl_loss"]})
    for cell in cells.values():
        if cell["count"]:
            cell["average_loss"] = round(cell["average_loss"] / cell["count"], 1)
    return {"mode": mode, "side": side, "cells": list(cells.values()), "total": sum(c["count"] for c in cells.values())}


def opening_explorer(username, side, fen=chess.STARTING_FEN, **selection):
    board = chess.Board(fen)
    games = selected_games(selection, username)
    records = _game_records(games)
    children = defaultdict(lambda: {"games": 0, "wins": 0, "draws": 0, "losses": 0,
                                    "accuracy": [], "cpl": [], "examples": []})
    matched = []
    for g in games:
        position = chess.Board(g["start_fen"])
        target = chess.Board(fen)
        path = []
        for r in records.get(g["id"], []):
            move = chess.Move.from_uci(r["uci"])
            san = position.san(move)
            path.append((position.fen(), r, move, san))
            position.push(move)
            if position.fen() == target.fen():
                break
        if position.fen() != target.fen():
            continue
        matched.append(g)
        for r in records.get(g["id"], []):
            if r["side"] != board.turn and False:
                pass
        # Select the next real move in the game at this position.
        node = next((p for p in path if p[0] == fen), None)
        if node:
            _, r, move, san = node
            item = children[san]
            item["san"] = san
            item["uci"] = r["uci"]
            item["games"] += 1
            user_white = player_side(g, username) == "white"
            score = 1 if g["result"] == ("1-0" if user_white else "0-1") else 0 if g["result"] in ("1-0", "0-1") else 0.5
            item["wins" if score == 1 else "losses" if score == 0 else "draws"] += 1
            item["accuracy"].append(r["strict_accuracy"])
            item["cpl"].append(r["cpl_loss"])
            if len(item["examples"]) < 3:
                item["examples"].append({"game_id": g["id"], "ply": r["ply"], "fen": fen,
                    "san": san, "uci": r["uci"], "best": r["best"],
                    "best_san": chess.Board(fen).san(chess.Move.from_uci(r["best"])) if r["best"] else None})
    result = []
    for item in children.values():
        item["accuracy"] = _mean(item["accuracy"])
        item["cpl"] = _mean(item["cpl"])
        item["win_rate"] = round(100 * (item["wins"] + 0.5 * item["draws"]) / item["games"], 1)
        result.append(item)
    result.sort(key=lambda x: (-x["games"], x["san"]))
    return {"fen": fen, "side": side, "games": len(matched), "moves": result,
            "can_reset": fen != chess.STARTING_FEN}


def structures(username, **selection):
    games = selected_games(selection, username)
    records = _game_records(games)
    groups = defaultdict(lambda: {"games": 0, "wins": 0, "accuracy": [], "cpl": [], "examples": []})
    for g in games:
        name = g["pawn_structure"] or "Нестандартная / Прочее"
        item = groups[name]
        item["name"] = name
        item["games"] += 1
        side = player_side(g, username)
        won = g["result"] == ("1-0" if side == "white" else "0-1")
        item["wins"] += won
        item["accuracy"].extend(r["strict_accuracy"] for r in records.get(g["id"], []) if r["side"] == side)
        item["cpl"].extend(r["cpl_loss"] for r in records.get(g["id"], []) if r["side"] == side)
        if len(item["examples"]) < 3:
            item["examples"].append({"game_id": g["id"], "opening": g["opening"], "result": g["result"]})
    return [{**item, "accuracy": _mean(item["accuracy"]), "cpl": _mean(item["cpl"]),
             "win_rate": round(100 * item["wins"] / item["games"], 1)}
            for item in sorted(groups.values(), key=lambda x: -x["games"])]


def deep_patterns(username, **selection):
    games = selected_games(selection, username)
    records = _game_records(games)
    result = []
    for key, label in SESSION_PATTERN.items():
        pattern = PATTERNS.get(key)
        # Reuse Phase A's real evidence query when available, then expose the
        # Phase B impact weighting alongside the original report.
        report = pattern.report(username, selection) if pattern else {"motif": label, "count": 0, "lever": 0, "evidence": []}
        result.append({"key": key, "label": label, "count": report["count"],
                       "lever": report["lever"], "evidence": report["evidence"][:8]})
    result.sort(key=lambda x: -x["lever"])
    return {"patterns": result}


def phase_b_context(username, selection):
    return {"overview": overview(username, **selection),
            "opening_explorer": opening_explorer(username, "white", **selection),
            "structures": structures(username, **selection),
            "period_compare": compare(username, "90", "30", **selection)}
