import json
from contextlib import nullcontext

import chess
import chess.pgn

from app.db.database import db, required, rows
from app.engine.scores import summary
from app.services.analytics import report
from app.services.puzzles import insert

NAMES = {
    "combat_accuracy": "Боевая точность",
    "strict_accuracy": "Объективная точность",
    "finishing_accuracy": "Чистота добивания",
    "practical_accuracy": "Практическая точность",
    "acpl": "ACPL",
    "top1_rate": "Top-1%",
}


def scores_text(scores):
    return " · ".join(
        f"{name}: {scores[k] if scores[k] is not None else '—'}" for k, name in NAMES.items()
    )


def instructions():
    sample = {
        "schema_version": "coach_prescription_v1",
        "summary": "Выводы с учётом размера выборки",
        "tasks": [{"title": "Упражнение", "instruction": "Действие на доске", "fen": None}],
        "weekly_focus": {
            "title": "Проверка ответов противника",
            "rules_before_move": ["Какие есть шахи?"],
            "recommended_themes": ["Висящая фигура"],
        },
        "custom_drills": [],
        "repertoire_updates": [],
        "sparring_tasks": [],
    }
    return [
        "",
        "## Ответ тренера",
        "Проверь закономерности на примерах и дай конкретные упражнения на русском языке.",
        "В custom_drills укажи fen, solution_uci (легальная линия), themes, prompt и explanation. "
        "Для repertoire_updates нужны side, title, fen, good_moves, bad_moves, idea_text и stop_rule. "
        "Для sparring_tasks нужны title, fen, side (white/black), bot_elo (1000–1800), goal (win/draw/mate), hint.",
        "```json",
        json.dumps(sample, ensure_ascii=False, indent=2),
        "```",
    ]


def dossier(username, **filters):
    data = report(username, **filters)
    text = [
        "# Досье ChessLab",
        f"Игрок: {username or 'общая коллекция'}. Партий: {data['games']}. "
        f"Разобрано: {data['reviewed']}. Ходов: {data['moves']}.",
        "Выборка: " + json.dumps(filters, ensure_ascii=False),
        scores_text(data),
        "",
        "## Причины ошибок",
    ]
    for reason in data["causes"]:
        text.append(
            f"- {reason['theme']}: {reason['count']} случаев, средняя потеря {reason['average_loss']} сп."
        )
        for m in reason["examples"]:
            text.append(
                f"  - №{m['game_id']}, полуход {m['ply']}, {m['san']}, лучший {m['best']}, FEN `{m['fen']}`"
            )
    text += ["", "## Мотив × психологический тег"]
    text.extend(f"- {r['motif']} × {r['tag']}: {r['count']}" for r in data["psych_matrix"])
    for key, name in (
        ("phase", "Фазы"),
        ("piece", "Фигуры"),
        ("spent", "Время на ход"),
        ("time", "Оставшееся время"),
    ):
        text += ["", "## " + name] + [
            f"- {m['name']}: {m['value']}% по {m['n']} ходам" for m in data[key]
        ]
    text += ["", "## Дебюты"] + [
        f"- {r['name']}: {r['games']} партий, {dict(r['results'])}" for r in data["openings"]
    ]
    text += ["", "## Критические моменты"] + [
        f"- №{m['game_id']}, полуход {m['ply']}: {m['san']} · {m['cpl_loss']} сп · FEN `{m['fen']}`"
        for m in data["critical"]
    ]
    return "\n".join(text + instructions())


def game_dossier(game_id):
    game = required("SELECT * FROM games WHERE id=?", (game_id,))
    moves = rows(
        "SELECT m.*,r.* FROM moves m LEFT JOIN reviews r USING(game_id,ply) WHERE m.game_id=? ORDER BY m.ply",
        (game_id,),
    )
    text = [
        f"# {game['white']} — {game['black']}",
        f"Рейтинги: {game['white_elo'] or '—'} / {game['black_elo'] or '—'}. "
        f"Результат: {game['result']}. {game['played']} · {game['control']} · {game['termination']}",
    ]
    for side, name in (("white", "Белые"), ("black", "Чёрные")):
        text.append(name + " — " + scores_text(summary([m for m in moves if m["side"] == side])))
    text += ["", "## Полный PGN", "```pgn", game["pgn"], "```", "", "## Критические моменты"]
    for m in moves:
        tags = json.loads(m["psych_tags"])
        if not (m["user_comment"] or tags or (m["loss"] or 0) >= 5 or (m["cpl_loss"] or 0) >= 70):
            continue
        board = chess.Board(m["fen"])
        board.push_uci(m["uci"])
        refutation = board.variation_san(
            chess.Move.from_uci(u) for u in json.loads(m["refutation_pv"] or "[]")
        )
        lines = json.loads(m["top_lines"] or "[]")
        text += [
            f"### Полуход {m['ply']} · {m['san']}",
            f"FEN: `{m['fen']}`",
            f"На часах: {m['clock'] if m['clock'] is not None else '—'} с · затрачено: {m['spent'] if m['spent'] is not None else '—'} с",
            f"Заметка: {m['user_comment'] or '—'} · {', '.join(tags)}",
            f"Ответ соперника по движку: {refutation or '—'}",
            "Лучшие продолжения: " + " | ".join(f"{v['san']} ({v['cp']} сп)" for v in lines[:2]),
            "Допущено: " + ", ".join(json.loads(m["allowed_motifs"] or "[]")),
            "Упущено: " + ", ".join(json.loads(m["missed_motifs"] or "[]")),
        ]
    return "\n".join(text + instructions())


def save_plan(plan, connection=None):
    extra = ("weekly_focus", "custom_drills", "repertoire_updates", "sparring_tasks")
    content = plan.model_dump_json(exclude={k for k in extra if not getattr(plan, k)})
    with (db() if connection is None else nullcontext(connection)) as conn:
        cur = conn.execute("INSERT OR IGNORE INTO prescriptions(content) VALUES(?)", (content,))
        if not cur.rowcount:
            return {
                "id": conn.execute(
                    "SELECT id FROM prescriptions WHERE content=?", (content,)
                ).fetchone()[0]
            }
        plan_id = cur.lastrowid
        for i, drill in enumerate(plan.custom_drills):
            key = f"coach:{plan_id}:{i}"
            themes = drill.themes if isinstance(drill.themes, str) else " · ".join(drill.themes)
            insert(conn, key, drill.fen, drill.solution_uci, themes, None, "coach")
            conn.execute(
                "UPDATE puzzles SET prompt=?,explanation=? WHERE external_id=?",
                (drill.prompt, drill.explanation, key),
            )
        for rep in plan.repertoire_updates:
            board = chess.Board(rep.fen)
            game = chess.pgn.Game()
            game.setup(board)
            game.headers["Event"] = rep.title
            game.comment = rep.idea_text + "\n[STOP] " + rep.stop_rule
            if rep.bad_moves:
                game.comment += " · Избегать: " + ", ".join(
                    board.san(chess.Move.from_uci(m)) for m in rep.bad_moves
                )
            for m in rep.good_moves:
                game.add_variation(chess.Move.from_uci(m))
            conn.execute(
                "INSERT INTO studies(title,kind,side,book,pgn) VALUES(?,'repertoire',?,'ИИ-тренер',?)",
                (rep.title, rep.side, str(game)),
            )
        for task in plan.sparring_tasks:
            conn.execute(
                "INSERT INTO sparring_positions(title,kind,fen,side,bot_elo,goal,hint) VALUES(?,'coach',?,?,?,?,?)",
                (task.title, task.fen, task.side, task.bot_elo, task.goal, task.hint),
            )
    return {"id": plan_id}


def active_focus():
    with db() as conn:
        row = conn.execute("""SELECT json_extract(content,'$.weekly_focus') FROM prescriptions
                      WHERE json_type(content,'$.weekly_focus')='object' AND created>=datetime('now','-7 days') ORDER BY id DESC LIMIT 1""").fetchone()
        return json.loads(row[0]) if row else None
