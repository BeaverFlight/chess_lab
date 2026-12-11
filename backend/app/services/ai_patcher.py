"""Preview and apply share the same write path. Preview rolls back its transaction."""

import hashlib
import json
import re
import sqlite3
from uuid import uuid4

import chess
import chess.pgn
import chess.svg
from pydantic import ValidationError

from app.db.database import db
from app.schemas.models import CoachPrescription, valid_fen
from app.schemas.patch import (
    Annotate,
    BlunderDrills,
    Envelope,
    EndgameLessons,
    ExchangeDrills,
    Lesson,
    Plan,
    ProphylaxisDrills,
    Puzzles,
    Repertoire,
    Sparring,
    Study,
    Wood,
    actions,
)
from app.services.puzzles import now
from app.services.repertoire import read_chapter


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)


def extract(text):
    blocks = re.findall(r"```(?:json)?\s*([\s\S]*?)```", text, re.IGNORECASE)
    for candidate in [text, *blocks]:
        try:
            obj = json.loads(candidate.strip())
        except ValueError:
            continue
        if isinstance(obj, dict) and "schema_version" in obj:
            return obj
    raise ValueError("Не найден JSON-объект с полем schema_version")


def normalize(board, tokens):
    pos = board.copy(stack=False)
    line = []
    for token in tokens:
        try:
            move = pos.parse_san(token)
            if move not in pos.legal_moves:
                raise ValueError()
        except ValueError as exc:
            raise ValueError(
                f"Нелегальный ход {token} на шаге {len(line) + 1}, FEN {pos.fen()}"
            ) from exc
        line.append(move.uci())
        pos.push(move)
    return line


def validated_game(pgn):
    game = read_chapter(pgn)
    # python-chess is deliberately forgiving about stray text outside comments.
    body = re.sub(
        r'^\s*\[\w+\s+"(?:\\.|[^"\\])*"\s*\]\s*$', "", pgn, flags=re.MULTILINE
    )
    body = re.sub(r"\{[^}]*\}|;[^\n]*|^%[^\n]*", " ", body, flags=re.MULTILINE)
    body = chess.pgn.MOVETEXT_REGEX.sub(" ", body)
    if re.sub(r"\d+\.(?:\.\.)?|[+#\s]", "", body):
        raise ValueError("Нераспознанная запись в тексте ходов PGN")
    stack = [(game, game.board())]
    while stack:
        node, board = stack.pop()
        for child in node.variations:
            if child.move not in board.legal_moves:
                raise ValueError("Нелегальный ход в дереве PGN")
            position = board.copy(stack=False)
            position.push(child.move)
            stack.append((child, position))
    return game


class Journal:
    def __init__(self, conn):
        self.conn = conn
        self.entries = []

    def read(self, table, key):
        row = self.conn.execute(f"SELECT * FROM {table} WHERE id=?", (key,)).fetchone()
        return dict(row) if row else None

    def write(self, table, values, key=None):
        before = self.read(table, key) if key is not None else None
        if before is None:
            cur = self.conn.execute(
                f"INSERT INTO {table} ({','.join(values)}) VALUES ({','.join('?' for _ in values)})",
                tuple(values.values()),
            )
            key = cur.lastrowid
        else:
            self.conn.execute(
                f"UPDATE {table} SET {','.join(k + '=?' for k in values)} WHERE id=?",
                (*values.values(), key),
            )
        self.entries.append(
            {
                "table": table,
                "key": key,
                "before": before,
                "after": self.read(table, key),
            }
        )
        return key


def chapter_anchor(journal, key, board, kind):
    row = journal.read("studies", key)
    if not row or row["kind"] != kind:
        raise ValueError("Целевая глава не найдена")
    game = read_chapter(row["pgn"])
    stack = [game]
    while stack:
        node = stack.pop()
        if node.board().fen() == board.fen():
            return game, node
        stack.extend(reversed(node.variations))
    raise ValueError("В целевой главе нет указанной исходной позиции")


def merge_chapter(target, source):
    pending = [(target, source)]
    while pending:
        dest, node = pending.pop()
        if node.comment and node.comment not in dest.comment:
            dest.comment = (dest.comment + " " + node.comment).strip()
        dest.nags.update(node.nags)
        for branch in node.variations:
            child = (
                dest.variation(branch.move)
                if dest.has_variation(branch.move)
                else dest.add_variation(branch.move)
            )
            pending.append((child, branch))


def write_action(journal, a, patch):
    conn = journal.conn
    if isinstance(a, Annotate):
        if not journal.read("games", a.game_id):
            raise ValueError(f"Партия №{a.game_id} не найдена")

        def note(ply, payload):
            journal.write(
                "game_annotations",
                {
                    "game_id": a.game_id,
                    "ply": ply,
                    "author": "coach",
                    "patch_id": patch,
                    "content": dump(payload),
                },
            )

        if not (a.move_notes or a.summary_md or a.takeaways):
            raise ValueError("Аннотация пуста")
        if a.summary_md or a.takeaways:
            note(0, {"summary_md": a.summary_md, "takeaways": a.takeaways})
        for item in a.move_notes:
            row = conn.execute(
                "SELECT fen FROM moves WHERE game_id=? AND ply=?", (a.game_id, item.ply)
            ).fetchone()
            if not row:
                raise ValueError(f"В партии нет полухода {item.ply}")
            payload = item.model_dump()
            for v in payload["variations"]:
                v["moves"] = normalize(chess.Board(row[0]), v["moves"])
            note(item.ply, payload)
        return {
            "заметок": len(a.move_notes),
            "вариантов": sum(len(n.variations) for n in a.move_notes),
        }
    if isinstance(a, Repertoire):
        board = chess.Board(valid_fen(a.base_fen))
        existing = conn.execute(
            "SELECT * FROM studies WHERE kind='repertoire' AND title=? AND book=? AND side=? ORDER BY id",
            (a.title, a.book, a.side),
        ).fetchall()
        game = chess.pgn.Game()
        game.setup(board)
        game.headers["Event"] = a.title
        key = None
        for row in existing:
            candidate = read_chapter(row["pgn"])
            if candidate.board().fen() == board.fen():
                key, game = row["id"], candidate
                break
        anchor = game
        if a.target_study_id is not None:
            key = a.target_study_id
            game, anchor = chapter_anchor(journal, key, board, "repertoire")
        for line in a.lines:
            node = anchor
            for i, uci in enumerate(normalize(board, line.moves)):
                move = chess.Move.from_uci(uci)
                node = (
                    node.variation(move)
                    if node.has_variation(move)
                    else node.add_variation(move)
                )
                if i == 0:
                    node.nags.add(
                        chess.pgn.NAG_GOOD_MOVE
                        if line.quality == "good"
                        else chess.pgn.NAG_MISTAKE
                    )
                    for comment in [
                        line.comment,
                        ("[STOP] " + line.stop_rule) if line.stop_rule else "",
                    ]:
                        if comment and comment not in node.comment:
                            node.comment = (node.comment + " " + comment).strip()
                    node.set_arrows(
                        [
                            *node.arrows(),
                            *(
                                chess.svg.Arrow(
                                    chess.parse_square(x),
                                    chess.parse_square(y),
                                    color=c,
                                )
                                for x, y, c in line.arrows
                            ),
                        ]
                    )
        values = {"pgn": str(game)}
        if key is None:
            values.update(title=a.title, book=a.book, kind="repertoire", side=a.side)
        journal.write("studies", values, key)
        return {"веток": len(a.lines)}
    if isinstance(a, (Study, Lesson)):
        game = validated_game(a.pgn)
        if isinstance(a, Study):
            if a.target_study_id is not None:
                chapter, anchor = chapter_anchor(
                    journal, a.target_study_id, game.board(), "study"
                )
                merge_chapter(anchor, game)
                journal.write("studies", {"pgn": str(chapter)}, a.target_study_id)
            else:
                journal.write(
                    "studies",
                    {
                        "title": a.title,
                        "book": a.book,
                        "side": a.side,
                        "kind": "study",
                        "pgn": str(game),
                    },
                )
            return {"глав": 1}
        nodes = [game, *game.mainline()]
        stops = []
        for stop in a.stops:
            if stop.ply >= len(nodes) - 1 or any(s["ply"] == stop.ply for s in stops):
                raise ValueError(f"Некорректная остановка на полуходе {stop.ply}")
            board = nodes[stop.ply].board()
            if board.turn != (a.side == "white"):
                raise ValueError("На остановке должна ходить обучаемая сторона")
            stops.append(
                {
                    **stop.model_dump(),
                    "accepted_moves": [
                        normalize(board, [m])[0] for m in stop.accepted_moves
                    ],
                }
            )
        game.headers.update(White=a.white, Black=a.black, Opening=a.opening)
        journal.write(
            "master_lessons",
            {
                "title": a.title,
                "collection": a.collection,
                "side": a.side,
                "pgn": str(game),
                "content": dump(stops),
            },
        )
        return {"уроков": 1, "остановок": len(stops)}
    if isinstance(a, Puzzles):
        forced_mode = (
            "exchange"
            if isinstance(a, ExchangeDrills)
            else "blunder_check"
            if isinstance(a, BlunderDrills)
            else "prophylaxis"
            if isinstance(a, ProphylaxisDrills)
            else None
        )
        for p in a.items:
            board = chess.Board(valid_fen(p.fen))
            line = normalize(board, p.moves)
            if p.source_game_id is not None and not journal.read(
                "games", p.source_game_id
            ):
                raise ValueError("Исходная партия не найдена")
            journal.write(
                "puzzles",
                {
                    "external_id": "patch:" + uuid4().hex,
                    "fen": board.fen(),
                    "line": dump(line),
                    "themes": " ".join(p.themes),
                    "source": "coach",
                    "due": now(),
                    "game_id": p.source_game_id,
                    "prompt": p.prompt,
                    "explanation": p.explanation,
                    "mode": forced_mode or p.mode,
                },
            )
        return {"задач": len(a.items)}
    if isinstance(a, EndgameLessons):
        for lesson in a.items:
            valid_fen(lesson.fen)
            journal.write("own_endgame_lessons", {**lesson.model_dump(exclude={"bot_elo"}),"slug":"coach-"+uuid4().hex})
        return {"уроков":len(a.items)}
    if isinstance(a, Sparring):
        for p in a.items:
            journal.write(
                "sparring_positions",
                {
                    **p.model_dump(),
                    "kind": "coach",
                    "goal": "win" if p.goal == "win_cleanly" else p.goal,
                },
            )
        return {"спаррингов": len(a.items)}
    if isinstance(a, Plan):
        journal.write(
            "prescriptions",
            {
                "content": dump(
                    {
                        "schema_version": "chesslab_patch_v2",
                        "patch_id": patch,
                        "summary": a.focus_title,
                        "tasks": [],
                        "weekly_focus": {
                            "title": a.focus_title,
                            "rules_before_move": a.rules_before_move,
                            "recommended_themes": a.recommended_themes,
                            "daily_quota": a.daily_quota.model_dump(),
                        },
                    }
                )
            },
        )
        return {"планов": 1}
    if isinstance(a, Wood):
        if a.min_rating > a.max_rating:
            raise ValueError("Минимальный рейтинг выше максимального")
        candidates = conn.execute(
            "SELECT id,themes FROM puzzles WHERE rating BETWEEN ? AND ? AND (unlock_at IS NULL OR unlock_at<=?) ORDER BY id",
            (a.min_rating, a.max_rating, now()),
        )
        ids = []
        for row in candidates:
            if not a.themes or set(a.themes).intersection(
                re.split(r"\s+·\s+|\s+", row["themes"])
            ):
                ids.append(row["id"])
                if len(ids) == a.size:
                    break
        if len(ids) < a.size:
            raise ValueError(
                f"В заданном диапазоне доступно {len(ids)} из {a.size} задач"
            )
        journal.write(
            "woodpecker_sets",
            {"name": a.title, "puzzle_ids": dump(ids), "started": now()},
        )
        return {"наборов": 1, "позиций в наборе": len(ids)}


def legacy_action(journal, raw):
    from app.services.ai_bridge import save_plan

    plan = CoachPrescription.model_validate(raw)
    tables = ("prescriptions", "puzzles", "studies", "sparring_positions")
    maxima = {
        t: journal.conn.execute(f"SELECT coalesce(max(id),0) FROM {t}").fetchone()[0]
        for t in tables
    }
    save_plan(plan, journal.conn)
    counts = {}
    for t, maximum in maxima.items():
        added = journal.conn.execute(
            f"SELECT * FROM {t} WHERE id>? ORDER BY id", (maximum,)
        ).fetchall()
        for row in added:
            journal.entries.append(
                {"table": t, "key": row["id"], "before": None, "after": dict(row)}
            )
        if added:
            counts[
                {
                    "prescriptions": "планов",
                    "puzzles": "задач",
                    "studies": "глав",
                    "sparring_positions": "спаррингов",
                }[t]
            ] = len(added)
    return counts


def process(text, selected=None):
    raw_envelope = extract(text)
    legacy = raw_envelope.get("schema_version") == "coach_prescription_v1"
    env = (
        Envelope(
            schema_version="chesslab_patch_v2",
            title="План тренера",
            summary_md=raw_envelope.get("summary", ""),
            actions=[raw_envelope],
        )
        if legacy
        else Envelope.model_validate(raw_envelope)
    )
    content = dump(env.model_dump())
    digest = hashlib.sha256(content.encode()).hexdigest()
    wanted = set(range(len(env.actions))) if selected is None else set(selected)
    if not wanted or not wanted.issubset(range(len(env.actions))):
        raise ValueError("Некорректный выбор действий")
    results = []
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        previous = {
            i
            for row in conn.execute(
                "SELECT selected FROM coach_patches WHERE digest=? AND undone=0",
                (digest,),
            )
            for i in json.loads(row[0])
        }
        patch = conn.execute(
            "INSERT INTO coach_patches(title,digest,content,selected,snapshot) VALUES(?,?,?,'[]','[]')",
            (env.title, digest, content),
        ).lastrowid
        journal = Journal(conn)
        applied = []
        for i in sorted(wanted):
            raw = env.actions[i]
            result = {
                "index": i,
                "type": "coach_prescription_v1"
                if legacy
                else raw.get("type", "?")
                if isinstance(raw, dict)
                else "?",
                "status": "ok",
                "reason": "",
                "counts": {},
            }
            results.append(result)
            if i in previous:
                result.update(status="warning", reason="Это действие уже применено")
                continue
            conn.execute("SAVEPOINT action")
            mark = len(journal.entries)
            try:
                result["counts"] = (
                    legacy_action(journal, raw)
                    if legacy
                    else write_action(journal, actions.validate_python(raw), patch)
                )
                if result["counts"]:
                    applied.append(i)
                else:
                    result.update(status="warning", reason="Этот план уже сохранён")
            except (ValueError, sqlite3.IntegrityError) as exc:
                conn.execute("ROLLBACK TO action")
                del journal.entries[mark:]
                reason = str(exc)
                if isinstance(exc, ValidationError):
                    reason = "Проверьте поля: " + ", ".join(
                        ".".join(map(str, e["loc"])) for e in exc.errors()
                    )
                result.update(status="error", reason=reason)
            finally:
                conn.execute("RELEASE action")
        if selected is None or not applied:
            conn.rollback()
            patch = None
        else:
            conn.execute(
                "UPDATE coach_patches SET selected=?,snapshot=? WHERE id=?",
                (dump(applied), dump(journal.entries), patch),
            )
            if any(e["table"]=="studies" for e in journal.entries):
                from app.services.opening_intelligence import sync_studies_to_graph
                sync_studies_to_graph(conn)
    return {
        "title": env.title,
        "summary_md": env.summary_md,
        "id": patch,
        "actions": results,
    }


def undo(patch_id):
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        journal = Journal(conn)
        patch = journal.read("coach_patches", patch_id)
        if not patch:
            raise KeyError("Патч не найден")
        if not patch["undone"]:
            for entry in reversed(json.loads(patch["snapshot"])):
                t, k, before = entry["table"], entry["key"], entry["before"]
                if journal.read(t, k) != entry["after"]:
                    raise ValueError(
                        "После импорта запись изменилась. Откат затронул бы более свежие данные."
                    )
                if (
                    t == "puzzles"
                    and conn.execute(
                        "SELECT 1 FROM woodpecker_sets,json_each(puzzle_ids) WHERE value=?",
                        (k,),
                    ).fetchone()
                ):
                    raise ValueError("Задача используется в другом наборе")
                try:
                    if before:
                        journal.write(t, before, k)
                    else:
                        conn.execute(f"DELETE FROM {t} WHERE id=?", (k,))
                except sqlite3.IntegrityError as exc:
                    raise ValueError("Запись уже используется в тренировке") from exc
            conn.execute("UPDATE coach_patches SET undone=1 WHERE id=?", (patch_id,))
            from app.services.opening_intelligence import sync_studies_to_graph
            sync_studies_to_graph(conn)
    return {"id": patch_id, "undone": True}
