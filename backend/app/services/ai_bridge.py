import json

import chess

from app.db.database import db, rows
from app.services.analytics import report


def dossier(username):
    data = report(username)
    text = [
        "# Досье ChessLab",
        "",
        f"Игрок: {username or 'обе стороны, общая коллекция'}",
        f"Партий: {data['games']}. Проанализировано: {data['reviewed']}. Оценено ходов: {data['moves']}.",
        f"Средняя точность: {data['accuracy'] if data['accuracy'] is not None else 'нет данных'}.",
        "",
        "## Статистика",
    ]
    for key, name in [("phase", "Фазы"), ("piece", "Фигуры"), ("time", "Время на часах")]:
        text.append(
            f"- {name}: "
            + (
                ", ".join(f"{r['name']} — {r['value']}% ({r['n']} ходов)" for r in data[key])
                or "нет данных"
            )
        )
    text += ["", "## Дебюты"] + [
        f"- {r['name']}: {r['games']} партий, {dict(r['results'])}" for r in data["openings"]
    ]
    text += ["", "## Критические позиции"]
    samples = rows(
        """SELECT m.*,g.white,g.black,r.loss,r.pv FROM moves m JOIN reviews r USING(game_id,ply)
        JOIN games g ON g.id=m.game_id WHERE r.loss>=5 AND (?='' OR
        (m.side='white' AND g.white=? COLLATE NOCASE) OR (m.side='black' AND g.black=? COLLATE NOCASE))
        ORDER BY loss DESC LIMIT 16""",
        (username, username, username),
    )
    for r in samples:
        board = chess.Board(r["fen"])
        pv = board.variation_san(chess.Move.from_uci(m) for m in json.loads(r["pv"])[:8])
        text += [
            f"- №{r['game_id']} {r['white']} — {r['black']}, полуход {r['ply']}: {r['san']}, "
            f"потеря {r['loss']:.1f} п.п. FEN: `{r['fen']}`. Вариант: {pv}."
        ]
    example = {
        "schema_version": "coach_prescription_v1",
        "summary": "Выводы по партиям",
        "tasks": [{"title": "Название упражнения", "instruction": "Что сделать на доске", "fen": None}],
    }
    text += [
        "",
        "## Запрос тренеру",
        "Объясни повторяющиеся решения игрока. Учитывай размер выборки. "
        "Для каждого упражнения укажи конкретное действие. Пиши по-русски. Верни JSON по образцу. "
        "В поле fen можно указать позицию из разбора.",
        "",
        "```json",
        json.dumps(example, ensure_ascii=False, indent=2),
        "```",
    ]
    return "\n".join(text)


def save_plan(plan):
    content = plan.model_dump_json()
    with db() as conn:
        conn.execute("INSERT OR IGNORE INTO prescriptions(content) VALUES(?)", (content,))
        return {
            "id": conn.execute("SELECT id FROM prescriptions WHERE content=?", (content,)).fetchone()[0]
        }
