"""Markdown exchanged with a coach. All chess continuations come from the engine or the game."""

import json
from contextlib import asynccontextmanager

import chess

from app.api.engine import tension
from app.config import settings
from app.db.database import library_db, db, required, rows
from app.engine.evaluator import cached, win_percent
from app.engine.scores import summary
from app.engine.uci_manager import UciEngine
from app.engine.scheduler import engine_session as scheduled_session, P1
from app.schemas.models import valid_fen
from app.schemas.patch import (
    Annotate,
    EndgameLessons, ExchangeDrills, BlunderDrills, ProphylaxisDrills,
    Lesson,
    Plan,
    Puzzles,
    Repertoire,
    Sparring,
    Study,
    Wood,
)
from app.services import ai_bridge, analytics, repertoire
from app.services import advanced_analytics, position_atlas
from app.engine.position_features import PositionFeatureExtractor, NOTE
from app.services.ai_patcher import normalize

PRESETS = {
    "game": [Annotate],
    "training": [Puzzles, ExchangeDrills, BlunderDrills, ProphylaxisDrills, EndgameLessons, Sparring, Wood, Plan],
    "repertoire": [Repertoire],
    "lesson": [Study, Lesson],
    "all": [Annotate, Repertoire, Study, Lesson, EndgameLessons, Puzzles, ExchangeDrills, BlunderDrills, ProphylaxisDrills, Sparring, Plan, Wood],
}
PIECES = ["", "пешка", "конь", "слон", "ладья", "ферзь", "король"]


def compact(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def contract(preset):
    if preset not in PRESETS:
        raise ValueError("Неизвестная цель тренера")
    specs = []
    definitions = {}
    for cls in PRESETS[preset]:
        schema = cls.model_json_schema()
        definitions.update(schema.pop("$defs", {}))
        specs.append(schema)
    return (
        "\n\n## Контракт ответа\nОбъясняй на русском. Опирайся на приложенные оценки. "
        "Верни один блок JSON: schema_version=chesslab_patch_v2, title, summary_md, actions. "
        "Поля и типы действий указаны в схеме ниже. Ходы — легальные SAN или UCI. "
        "В annotate_game ply=1 означает первый сыгранный полуход; варианты и стрелки начинаются ДО него. "
        "В остановках урока ply — число уже сыгранных полуходов.\n"
        + compact({"$defs": definitions, "oneOf": specs})
    )


def inventory(board):
    return " · ".join(
        ("Белые" if color else "Чёрные")
        + ": "
        + ", ".join(
            f"{PIECES[p.piece_type]} {chess.square_name(s)}"
            for s, p in sorted(board.piece_map().items())
            if p.color == color
        )
        for color in chess.COLORS
    )


@asynccontextmanager
async def engine_session():
    cfg = settings()
    async with scheduled_session(cfg,P1) as engine:
        yield engine, cfg


async def calculation(session, board, include_tension=True):
    engine, cfg = session
    result = await cached(
        engine, board, cfg.deep_depth, 3, time_limit=cfg.position_time_limit
    )
    lines = [f"FEN: {board.fen()}", inventory(board), "MultiPV (оценки за белых):"]
    for i, v in enumerate(result["top_lines"], 1):
        score = f"мат {v['mate']}" if v["mate"] is not None else f"{v['cp']} сп"
        lines.append(f"{i}. {v['san']} ({score}, глубина {v['depth']})")
    threat = "неприменима"
    if not board.is_check() and not board.is_game_over():
        passed = board.copy(stack=False)
        passed.push(chess.Move.null())
        value = await cached(
            engine,
            passed,
            min(8, cfg.deep_depth),
            1,
            time_limit=cfg.position_time_limit,
        )
        if value["pv"]:
            threat = passed.san(chess.Move.from_uci(value["pv"][0]))
    lines.append("Угроза при передаче хода: " + threat)
    if include_tension:
        for cell in tension(board.fen()):
            color = cell["defender"]
            if color:
                enemy = "black" if color == "white" else "white"
                lines.append(
                    f"{cell['square']}: ⚔ {','.join(cell[enemy + '_attackers']) or '—'} / 🛡 {','.join(cell[color + '_attackers']) or '—'}"
                )
    return "\n".join(lines)


def moves_for(game_id):
    return rows(
        "SELECT m.*,r.* FROM moves m LEFT JOIN reviews r USING(game_id,ply) WHERE m.game_id=? ORDER BY m.ply",
        (game_id,),
    )


def move_facts(m):
    board = chess.Board(m["fen"])
    board.push_uci(m["uci"])
    ref = board.variation_san(
        chess.Move.from_uci(t) for t in json.loads(m["refutation_pv"] or "[]")
    )
    lines = json.loads(m["top_lines"] or "[]")
    gap = m.get("critical_gap_cp")
    if gap is None:
        gap = abs(lines[0]["cp"] - lines[1]["cp"]) if len(lines) > 1 else None
    sign = 1 if m["side"] == "white" else -1
    chances = [
        round(win_percent(sign * m[k]), 1) if m[k] is not None else "—"
        for k in ("cp_before", "cp")
    ]
    return (
        f"Win% игрока до/после: {chances[0]} / {chances[1]}. Отрыв первой линии: {gap if gap is not None else '—'} сп. "
        f"Полуход {m['ply']}: {m['san']}. Часы: {m['clock']} с, затрачено: {m['spent']} с. "
        f"Потеря: {m['cpl_loss']} сп, {m['loss']} п.п. Ответ: {ref or 'нет расчёта'}.\n"
        f"Заметка: {m['user_comment']} · {m['psych_tags']}. Допущено: {m['allowed_motifs'] or '[]'}. "
        f"Упущено: {m['missed_motifs'] or '[]'}."
    )


async def game_context(game_id, mode):
    g = required("SELECT * FROM games WHERE id=?", (game_id,))
    moves = moves_for(game_id)
    parts = [
        f"# Партия №{game_id}: {g['white']} — {g['black']}",
        f"{g['white_elo'] or '—'} / {g['black_elo'] or '—'} · {g['control']} · {g['result']}",
    ]
    for side in ("white", "black"):
        parts.append(
            ("Белые" if side == "white" else "Чёрные")
            + ": "
            + ai_bridge.scores_text(summary([m for m in moves if m["side"] == side]))
        )
    username = settings().username
    deviation = (
        next(
            (
                x
                for x in repertoire.deviations(username, game_id)
                if x["game_id"] == game_id
            ),
            None,
        )
        if username
        else None
    )
    parts.append(
        "Отклонение от репертуара: "
        + (compact(deviation) if deviation else "нет данных")
    )
    if mode == "full":
        parts += ["## Полный PGN", "```pgn", g["pgn"], "```"]
    parts += ["## Ключевые моменты"]
    annotations = rows(
        "SELECT ply,author,content FROM game_annotations WHERE game_id=? ORDER BY ply,id",
        (game_id,),
    )
    marked = {r["ply"] for r in annotations}
    important = []
    for m in moves:
        lines = json.loads(m["top_lines"] or "[]")
        gap = m["critical_gap_cp"]
        if gap is None:
            gap = abs(lines[0]["cp"] - lines[1]["cp"]) if len(lines) > 1 else 0
        if (
            m["ply"] in marked
            or gap >= 150
            or (m["loss"] or 0) >= 10
            or (m["cpl_loss"] or 0) >= 100
            or m["user_comment"]
            or json.loads(m["psych_tags"])
        ):
            important.append(m)
    if important:
        async with engine_session() as session:
            for m in important:
                parts.extend(
                    [
                        move_facts(m),
                        "Позиционные последствия (эвристика): " + compact(position_atlas.move_context(game_id, m["ply"])),
                        await calculation(session, chess.Board(m["fen"]), False),
                    ]
                )
    else:
        parts.append(
            "В сохранённом анализе нет отмеченных позиций."
            if g["reviewed"]
            else "Партия ещё не проанализирована."
        )
    if annotations:
        parts += ["## Предыдущие заметки", compact(annotations)]
    return "\n".join(parts)


async def position_context(fen, game_id, ply):
    board = chess.Board(valid_fen(fen))
    parts = ["# Текущая позиция"]
    if game_id is not None:
        g = required("SELECT start_fen FROM games WHERE id=?", (game_id,))
        moves = moves_for(game_id)
        if ply is None or not 0 <= ply <= len(moves):
            raise ValueError("Некорректный номер полухода")
        anchor = chess.Board(g["start_fen"])
        for m in moves[:ply]:
            anchor.push_uci(m["uci"])
        if anchor.fen() != board.fen():
            raise ValueError("Позиция не совпадает с указанным полуходом партии")
        board = anchor
        parts += [
            f"Партия №{game_id}. Сыграно полуходов: {ply}. Следующий ход для аннотации: {ply + 1}.",
            "Соседние ходы: "
            + " · ".join(
                f"{m['ply']} {m['san']}" for m in moves[max(0, ply - 3) : ply + 3]
            ),
        ]
        for m in moves[max(0, ply - 1) : ply + 1]:
            parts.append(move_facts(m))
    parts.append("Позиционные признаки: " + NOTE + "\\n" + compact(PositionFeatureExtractor().extract(board)))
    if game_id is not None:
        for m in moves[max(0, ply - 1):ply + 1]:
            parts.append("Позиционные последствия: " + compact(position_atlas.move_context(game_id, m["ply"])))
    async with engine_session() as session:
        parts.append(await calculation(session, board))
    return "\n".join(parts)


def analytics_context(selection, theme):
    data = analytics.report(settings().username, **selection)
    if theme:
        username = settings().username
        matches = []
        with db() as conn:
            for g in analytics.selected_games(conn, username, **selection):
                side = (
                    (
                        "white"
                        if g["white"].casefold() == username.casefold()
                        else "black"
                    )
                    if username
                    else selection["side"]
                )
                for row in conn.execute(
                    """SELECT m.game_id,m.ply,m.fen,m.san,r.best,r.cpl_loss,r.loss
                    FROM moves m JOIN reviews r USING(game_id,ply) WHERE game_id=? AND (?='' OR m.side=?)
                    AND EXISTS(SELECT 1 FROM json_each(r.allowed_motifs) WHERE value=?
                        UNION ALL SELECT 1 FROM json_each(r.missed_motifs) WHERE value=?) ORDER BY m.ply""",
                    (g["id"], side, side, theme, theme),
                ):
                    matches.append(dict(row))
        data = {
            "positions": matches,
            "theme": theme,
            "games": data["games"],
            "causes": [c for c in data["causes"] if c["theme"] == theme],
        }
    from app.services import preparation
    practice = preparation.report(settings().username, **selection)
    data["preparation"] = {k: practice[k] for k in ("sessions","coverage","games","journal_counts","needs_side")}
    data["preparation"]["top_openings"] = practice["openings"][:8]
    data["phase_b"] = advanced_analytics.phase_b_context(settings().username, selection)
    from app.services import style_analysis
    dna=style_analysis.profile(settings().username,**selection)
    data["chess_dna"]={k:v for k,v in dna.items() if k!="evolution"}
    data["practical_chess"]=style_analysis.practical_profile(settings().username,**selection)
    from app.services import skill_graph
    data["skill_graph_global"] = skill_graph.graph()
    from app.services import cognitive_lab
    data["cognitive_lab"] = cognitive_lab.analytics()
    from app.services import opening_intelligence
    sides = [selection["side"]] if selection.get("side") in ("white","black") else ["white","black"]
    data["opening_intelligence"] = {side: {
        "passports": opening_intelligence.passports(side, selection.get("category",""))[:12],
        "gaps": opening_intelligence.gaps(side, selection.get("category",""))[:12],
    } for side in sides}
    data["cognitive_lab_note"] = "Наблюдения по выполнению заданий, не психологический диагноз."
    data["skill_graph_note"] = "Карта навыков общая, не ограничена фильтрами этого аудита. Первопричины — гипотезы, а не диагноз."
    return "# Аудит выборки\nФильтры: " + compact(selection) + "\n" + compact(data)


async def study_context(chapter_id, fen):
    chapter = repertoire.chapter(chapter_id)
    game = repertoire.read_chapter(chapter["pgn"])
    parts = [
        f"# Глава №{chapter_id}: {chapter['book']} · {chapter['title']}",
        chapter["pgn"],
        f"Для дополнения этой главы используй target_study_id={chapter_id} и исходную позицию ветки.",
    ]
    stack = [(game, game.board())]
    seen = set()
    while stack:
        node, board = stack.pop()
        if board.fen() not in seen:
            seen.add(board.fen())
            parts.append(
                board.fen()
                + " · "
                + compact(
                    repertoire.position_stats(
                        board.fen(), settings().username, chapter["side"]
                    )
                )
            )
        for child in reversed(node.variations):
            pos = board.copy(stack=False)
            pos.push(child.move)
            stack.append((child, pos))
    async with engine_session() as session:
        parts.append(
            await calculation(session, chess.Board(valid_fen(fen or chapter["fen"])))
        )
    return "\n".join(parts)


async def puzzle_context(puzzle_id, played):
    source, _, key = str(puzzle_id).rpartition(":")
    if source=="lib":
        with library_db() as conn:
            p=conn.execute("SELECT fen,line_uci AS line,prompt FROM lib_puzzles WHERE id=?",(key,)).fetchone()
            if p is None: raise KeyError("Задача не найдена")
    else:
        p = required("SELECT * FROM puzzles WHERE id=?", (key,))
    board = chess.Board(p["fen"])
    parts = [
        f"# Задача №{puzzle_id}",
        p["prompt"] or "",
        board.fen(),
        "Правильная линия: "
        + board.variation_san(chess.Move.from_uci(m) for m in json.loads(p["line"])),
    ]
    line = normalize(board, played.split())
    if line:
        parts.append(
            "Сыграно: " + board.variation_san(chess.Move.from_uci(m) for m in line)
        )
        for u in line:
            board.push_uci(u)
    async with engine_session() as session:
        parts.append(await calculation(session, board))
    return "\n".join(parts)


def cognitive_context():
    from app.services import cognitive_lab
    return "# Журнал мышления\n" + compact(cognitive_lab.analytics()) + "\nПричины ошибок — проверяемые гипотезы по шахматным заданиям, не оценка личности. Предложи упражнения на основании фактических примеров и объёма выборки."
