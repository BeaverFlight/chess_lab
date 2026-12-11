import json
import random
from datetime import datetime, timedelta, timezone

import chess
from fsrs import Card, Rating, Scheduler

from app.db.database import drill_db, db, library_db, one
from app.services import coach_drills
from app.services import puzzles as personal_puzzles

scheduler = Scheduler()


def now():
    return datetime.now(timezone.utc).isoformat()


def _ref(row, prefix="lib"):
    result = dict(row)
    result["id"] = f"{prefix}:{row['id']}"
    if prefix == "lib":
        result["themes"] = json.loads(result["themes"])
        result.pop("line_uci", None)
    return result


def _library_puzzle(puzzle_id):
    with library_db() as conn:
        row = conn.execute("SELECT * FROM lib_puzzles WHERE id=?", (puzzle_id,)).fetchone()
    if not row:
        raise KeyError("Задача библиотеки не найдена")
    return _ref(row)


def _personal_puzzle(puzzle_id):
    row = one("SELECT * FROM puzzles WHERE id=?", (puzzle_id,))
    if not row:
        raise KeyError("Личная задача не найдена")
    return _ref(row, "personal")


def get_puzzle(ref):
    prefix, _, raw_id = ref.partition(":")
    if not raw_id.isdigit():
        raise ValueError("Некорректный идентификатор задачи")
    return _library_puzzle(int(raw_id)) if prefix == "lib" else _personal_puzzle(int(raw_id))


def record_progress(item_type, item_id, correct, score=100, connection=None, evidence=None):
    from contextlib import nullcontext

    with (nullcontext(connection) if connection is not None else db()) as conn:
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        old = conn.execute(
            "SELECT * FROM library_progress WHERE item_type=? AND item_id=?",
            (item_type, item_id),
        ).fetchone()
        card = Card.from_json(old["fsrs_card"]) if old and old["fsrs_card"] else Card()
        card, _ = scheduler.review_card(card, Rating.Good if correct else Rating.Again)
        due = card.due.isoformat()
        conn.execute(
            """INSERT INTO library_progress
            (item_type,item_id,status,wins,attempts,best_score,fsrs_card,due,updated)
            VALUES(?,?,?,?,?,?,?,?,?)
            ON CONFLICT(item_type,item_id) DO UPDATE SET
            status=excluded.status,wins=library_progress.wins+excluded.wins,
            attempts=library_progress.attempts+1,
            best_score=max(coalesce(library_progress.best_score,0),excluded.best_score),
            fsrs_card=excluded.fsrs_card,due=excluded.due,updated=excluded.updated""",
            (
                item_type,
                item_id,
                "solved" if correct else "learning",
                int(correct),
                1,
                score,
                card.to_json(),
                due,
                now(),
            ),
        )
        from app.services.skill_graph import DRILL_SKILLS, record_opportunity, record_puzzle, sparring_skills
        attempt_no = (old["attempts"] if old else 0) + 1
        ref = f"{item_type}:library:{item_id}:attempt:{attempt_no}"
        if item_type == "puzzle":
            with library_db() as content:
                puzzle = content.execute("SELECT * FROM lib_puzzles WHERE id=?", (item_id,)).fetchone()
            if puzzle:
                record_puzzle(conn,puzzle,ref,correct)
        elif item_type == "repertoire":
            from app.services.opening_intelligence import refresh_fsrs
            refresh_fsrs(conn)
            card_row = conn.execute("SELECT fen FROM repertoire_cards WHERE id=?", (item_id,)).fetchone()
            if card_row:
                record_opportunity("opening.repertoire_knowledge","repertoire",ref,card_row["fen"],correct,connection=conn)
        elif evidence is not None and item_type in DRILL_SKILLS:
            record_opportunity(DRILL_SKILLS[item_type],"puzzle",ref,evidence["fen"],correct,connection=conn)
        elif evidence is not None and item_type=="endgame":
            for skill in sparring_skills(evidence):
                record_opportunity(skill,"sparring",ref,evidence["fen"],correct,connection=conn)
        from app.services.daily import credit
        credit(conn,item_type,item_id)
    return due


def _progress_due(item_type, item_id):
    row = one(
        "SELECT due FROM library_progress WHERE item_type=? AND item_id=?",
        (item_type, item_id),
    )
    return row["due"] if row else None


def next_library(source="", themes=None, min_rating=None, max_rating=None):
    clauses, args = [], []
    if source in ("starter", "lichess"):
        clauses.append("source=?")
        args.append(source)
    if min_rating is not None:
        clauses.append("rating>=?")
        args.append(min_rating)
    if max_rating is not None:
        clauses.append("rating<=?")
        args.append(max_rating)
    if themes:
        placeholders = ",".join("?" for _ in themes)
        clauses.append(
            f"EXISTS(SELECT 1 FROM lib_puzzle_themes t WHERE t.puzzle_id=lib_puzzles.id AND t.theme IN ({placeholders}))"
        )
        args.extend(themes)
    where = " AND ".join(clauses) or "1"
    with library_db() as conn:
        candidates = conn.execute(
            f"SELECT * FROM lib_puzzles WHERE {where} ORDER BY RANDOM() LIMIT 200", args
        ).fetchall()
    available = [
        row
        for row in candidates
        if not (due := _progress_due("puzzle", row["id"])) or due <= now()
    ]
    return _ref(random.choice(available)) if available else None


def next_puzzle(
    source="",
    themes=None,
    min_rating=None,
    max_rating=None,
    ignore_quarantine=False,
    set_id=None,
):
    themes = themes or []
    if set_id:
        entry = one("SELECT * FROM woodpecker_sets WHERE id=?", (set_id,))
        if not entry:
            raise KeyError("Набор не найден")
        refs = json.loads(entry["puzzle_ids"])
        if not refs or entry["cursor"] >= len(refs):
            raise ValueError("Набор завершён")
        return {
            **get_puzzle(refs[entry["cursor"]]),
            "round": entry["round"],
            "cursor": entry["cursor"],
            "size": len(refs),
        }
    if source in ("personal", "coach"):
        row = personal_puzzles.next_puzzle(
            source,
            themes[0] if themes else "",
            min_rating,
            max_rating,
            ignore_quarantine,
        )
        return _ref(row, "personal") if row else None
    result = next_library("" if source in ("", "all") else source, themes, min_rating, max_rating)
    if result:
        return result
    row = personal_puzzles.next_puzzle(
        "personal" if source in ("", "all") else source,
        themes[0] if themes else "",
        min_rating,
        max_rating,
        ignore_quarantine,
    )
    return _ref(row, "personal") if row else None


def library_attempt(puzzle_id, moves, track=True):
    with library_db() as conn:
        row = conn.execute("SELECT * FROM lib_puzzles WHERE id=?", (puzzle_id,)).fetchone()
    if not row:
        raise KeyError("Задача не найдена")
    line = json.loads(row["line_uci"])
    if not moves or len(moves) % 2 != 1 or moves[:-1] != line[: len(moves) - 1]:
        raise ValueError("Некорректная последовательность ходов")
    board = chess.Board(row["fen"])
    for uci in moves:
        move = chess.Move.from_uci(uci)
        if move not in board.legal_moves:
            raise ValueError("Нелегальный ход задачи")
        board.push(move)
    mate = board.is_checkmate()
    correct = moves == line[: len(moves)] or mate
    reply = line[len(moves)] if correct and not mate and len(moves) < len(line) else None
    finished = mate or not correct or len(moves) + int(reply is not None) >= len(line)
    due = record_progress("puzzle", puzzle_id, correct) if finished and track else None
    solution_board = chess.Board(row["fen"])
    return {
        "correct": correct,
        "reply": reply,
        "finished": finished,
        "solution": solution_board.variation_san(
            [chess.Move.from_uci(move) for move in line]
        )
        if finished
        else None,
        "explanation": row["explanation"] if finished else None,
        "due": due,
        "played_uci": None,
        "refutation_pv": [],
    }


def attempt(ref, moves, ignore_quarantine=False, set_id=None, round_number=None):
    entry = None
    refs = []
    if set_id:
        entry = one("SELECT * FROM woodpecker_sets WHERE id=?", (set_id,))
        if not entry:
            raise KeyError("Набор не найден")
        refs = json.loads(entry["puzzle_ids"])
        if (
            entry["cursor"] >= len(refs)
            or refs[entry["cursor"]] != ref
            or entry["round"] != round_number
        ):
            raise ValueError("Очередь набора изменилась")
    prefix, _, raw_id = ref.partition(":")
    if prefix == "lib":
        result = library_attempt(int(raw_id), moves, track=not set_id)
    elif prefix == "personal":
        result = personal_puzzles.attempt(
            int(raw_id), moves, ignore_quarantine=ignore_quarantine
        )
    else:
        raise ValueError("Некорректный идентификатор задачи")
    if result["finished"] and entry:
        correct = entry["correct"] + int(result["correct"])
        attempts = entry["attempts"] + 1
        cursor = entry["cursor"] + 1
        elapsed = (
            datetime.now(timezone.utc) - datetime.fromisoformat(entry["started"])
        ).total_seconds()
        with db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if cursor == len(refs):
                accuracy = round(100 * correct / attempts, 2)
                conn.execute(
                    """INSERT INTO woodpecker_runs(set_id,round,seconds,accuracy,correct,attempts,finished)
                    VALUES(?,?,?,?,?,?,?) ON CONFLICT(set_id,round) DO NOTHING""",
                    (set_id, entry["round"], elapsed, accuracy, correct, attempts, now()),
                )
                changed = conn.execute(
                    """UPDATE woodpecker_sets SET cursor=0,round=round+1,started=?,round_seconds=0,
                    last_seconds=?,correct=0,attempts=0 WHERE id=? AND cursor=? AND round=?""",
                    (now(), elapsed, set_id, entry["cursor"], entry["round"]),
                ).rowcount
                result["run"] = {"seconds": elapsed, "accuracy": accuracy}
            else:
                changed = conn.execute(
                    """UPDATE woodpecker_sets SET cursor=?,round_seconds=?,correct=?,attempts=?
                    WHERE id=? AND cursor=? AND round=?""",
                    (
                        cursor,
                        elapsed,
                        correct,
                        attempts,
                        set_id,
                        entry["cursor"],
                        entry["round"],
                    ),
                ).rowcount
            if not changed:
                raise ValueError("Попытка уже обновлена")
            if prefix == "lib":
                from app.services.skill_graph import record_puzzle
                with library_db() as content:
                    puzzle = content.execute("SELECT * FROM lib_puzzles WHERE id=?", (int(raw_id),)).fetchone()
                if puzzle:
                    record_puzzle(conn,puzzle,f"puzzle:wood:{set_id}:{round_number}:{entry['cursor']}",result["correct"])
    return result


def create_woodpecker(body):
    if body.min_rating > body.max_rating:
        raise ValueError("Минимальный рейтинг выше максимального")
    personal_count = round(body.size * body.personal_percent / 100)
    library_count = body.size - personal_count
    refs = []
    with library_db() as conn:
        clauses = ["rating BETWEEN ? AND ?"]
        args = [body.min_rating, body.max_rating]
        if body.themes:
            placeholders = ",".join("?" for _ in body.themes)
            clauses.append(
                f"EXISTS(SELECT 1 FROM lib_puzzle_themes t WHERE t.puzzle_id=lib_puzzles.id AND t.theme IN ({placeholders}))"
            )
            args.extend(body.themes)
        rows = conn.execute(
            f"SELECT id FROM lib_puzzles WHERE {' AND '.join(clauses)} ORDER BY RANDOM() LIMIT ?",
            (*args, library_count),
        ).fetchall()
        refs.extend(f"lib:{row[0]}" for row in rows)
    if personal_count:
        with db() as conn:
            rows = conn.execute(
                "SELECT id FROM puzzles WHERE source='personal' ORDER BY RANDOM() LIMIT ?",
                (personal_count,),
            ).fetchall()
            refs.extend(f"personal:{row[0]}" for row in rows)
    if len(refs) != body.size:
        raise ValueError(f"Доступно {len(refs)} из {body.size} задач")
    random.shuffle(refs)
    with db() as conn:
        set_id = conn.execute(
            """INSERT INTO woodpecker_sets
            (name,puzzle_ids,started,theme_filters,personal_percent) VALUES(?,?,?,?,?)""",
            (
                body.name,
                json.dumps(refs),
                now(),
                json.dumps(body.themes),
                body.personal_percent,
            ),
        ).lastrowid
    return {"id": set_id, "size": body.size}


def woodpecker_sets():
    return [
        dict(row)
        for row in db_rows(
            """SELECT id,name,round,cursor,round_seconds,last_seconds,personal_percent,
            json_array_length(puzzle_ids) AS size FROM woodpecker_sets ORDER BY id DESC"""
        )
    ]


def woodpecker_runs(set_id):
    return db_rows(
        "SELECT round,seconds,accuracy,correct,attempts,finished FROM woodpecker_runs WHERE set_id=? ORDER BY round",
        (set_id,),
    )


def db_rows(sql, args=()):
    with db() as conn:
        return [dict(row) for row in conn.execute(sql, args)]


def exchange_list(card_id=None):
    coach_drills.sync()
    with drill_db() as conn:
        return [
            {**dict(row), "themes": json.loads(row["themes"])}
            for row in conn.execute(
                """SELECT id,fen,side,candidate_move_uci,candidate_move_san,themes,source
                FROM exchange_drills WHERE (? IS NULL OR id=?) ORDER BY RANDOM() LIMIT 100""", (card_id,card_id)
            )
        ]


def exchange_attempt(drill_id, exchange, move):
    with drill_db() as conn:
        row = conn.execute("SELECT * FROM exchange_drills WHERE id=?", (drill_id,)).fetchone()
    if not row:
        raise KeyError("Карточка размена не найдена")
    best = json.loads(row["best_moves_uci"])
    decision = exchange == bool(row["should_exchange"])
    move_correct = move in best
    correct = decision and move_correct
    record_progress("exchange", drill_id, correct, 100 * (int(decision) + int(move_correct)) / 2,evidence=row)
    return {
        "correct": correct,
        "decision_correct": decision,
        "move_correct": move_correct,
        "should_exchange": bool(row["should_exchange"]),
        "best_moves_uci": best,
        "explanation_md": row["explanation_md"],
    }


def blunder_list(card_id=None):
    coach_drills.sync()
    with drill_db() as conn:
        result = []
        for row in conn.execute("SELECT * FROM blunder_drills WHERE (? IS NULL OR id=?) ORDER BY RANDOM() LIMIT 100", (card_id,card_id)):
            candidates = [
                {"uci": c["uci"], "san": c["san"]}
                for c in json.loads(row["candidates_json"])
            ]
            # The safe move is first in the source pack; never leak it by position or color.
            random.shuffle(candidates)
            result.append(
                {
                    "id": row["id"],
                    "fen": row["fen"],
                    "side": row["side"],
                    "candidates": candidates,
                    "source": row["source"],
                    "source_game_id": row["source_game_id"],
                }
            )
        return result


def blunder_attempt(drill_id, move):
    with drill_db() as conn:
        row = conn.execute("SELECT * FROM blunder_drills WHERE id=?", (drill_id,)).fetchone()
    if not row:
        raise KeyError("Карточка зевка не найдена")
    candidates = json.loads(row["candidates_json"])
    candidate = next((c for c in candidates if c["uci"] == move), None)
    if candidate is None:
        raise ValueError("Выберите один из трёх предложенных ходов")
    correct = move == row["safe_move_uci"]
    record_progress("blunder", drill_id, correct,evidence=row)
    return {
        "correct": correct,
        "safe_move_uci": row["safe_move_uci"],
        "refutation": [] if correct else candidate.get("refutation", [])[:3],
        "explanation": "Надёжный ход сохраняет позицию."
        if correct
        else json.loads(row["trap_explanations_json"]).get(move, "Ход наказывается соперником."),
    }


def prophylaxis_list(card_id=None):
    coach_drills.sync()
    with drill_db() as conn:
        return [
            dict(row)
            for row in conn.execute(
                "SELECT id,fen,side,source,source_game_id FROM prophylaxis_drills WHERE (? IS NULL OR id=?) ORDER BY RANDOM() LIMIT 100", (card_id,card_id)
            )
        ]


def prophylaxis_attempt(drill_id, step, move):
    with drill_db() as conn:
        row = conn.execute("SELECT * FROM prophylaxis_drills WHERE id=?", (drill_id,)).fetchone()
    if not row:
        raise KeyError("Задача профилактики не найдена")
    if step == 1:
        correct = move == row["threat_uci"]
        if correct:
            with db() as conn:
                conn.execute("INSERT OR IGNORE INTO prophylaxis_steps VALUES(?)",(drill_id,))
        return {
            "correct": correct,
            "step": 2 if correct else 1,
            "threat_uci": row["threat_uci"] if correct else None,
            "threat_san": row["threat_san"] if correct else None,
            "threat_explanation": row["threat_explanation"] if correct else None,
        }
    defenses = json.loads(row["defense_moves_uci"])
    correct = move in defenses
    with db() as conn:
        if not conn.execute("DELETE FROM prophylaxis_steps WHERE drill_id=?",(drill_id,)).rowcount:
            raise ValueError("Сначала найдите угрозу соперника")
        record_progress("prophylaxis", drill_id, correct, connection=conn,evidence=row)
    return {
        "correct": correct,
        "step": 3,
        "threat_uci": row["threat_uci"],
        "threat_san": row["threat_san"],
        "threat_explanation": row["threat_explanation"],
        "defense_moves_uci": defenses,
        "defense_explanation": row["defense_explanation"],
    }


def calculation_puzzle():
    with library_db() as conn:
        rows = conn.execute(
            "SELECT * FROM lib_puzzles WHERE json_array_length(line_uci) BETWEEN 3 AND 4 ORDER BY RANDOM() LIMIT 1"
        ).fetchall()
    return _ref(rows[0]) if rows else None


def calculation_attempt(puzzle_id, moves):
    with library_db() as conn:
        row = conn.execute("SELECT * FROM lib_puzzles WHERE id=?", (puzzle_id,)).fetchone()
    if not row:
        raise KeyError("Задача расчёта не найдена")
    line = json.loads(row["line_uci"])
    if len(line) not in (3, 4):
        raise ValueError("Задача не предназначена для слепого расчёта")
    correct = moves == line
    record_progress("calculation", puzzle_id, correct,evidence=row)
    board = chess.Board(row["fen"])
    return {
        "correct": correct,
        "solution_uci": line,
        "solution": board.variation_san([chess.Move.from_uci(move) for move in line]),
        "explanation": row["explanation"],
    }
