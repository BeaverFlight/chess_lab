import csv
import json
from datetime import datetime, timedelta, timezone

import chess
from fsrs import Card, Rating, Scheduler

from app.config import settings
from app.db.database import db, one, rows

scheduler = Scheduler()


def now():
    return datetime.now(timezone.utc).isoformat()


def validate_line(fen, line):
    board = chess.Board(fen)
    if not board.is_valid() or not line:
        raise ValueError("Некорректная позиция или пустой вариант")
    for move in line:
        parsed = chess.Move.from_uci(move)
        if parsed not in board.legal_moves:
            raise ValueError("Нелегальный ход решения")
        board.push(parsed)


def insert(conn, key, fen, line, themes, rating, source, game_id=None):
    return conn.execute(
        """INSERT OR IGNORE INTO puzzles(external_id,fen,line,themes,rating,source,due,game_id)
                      VALUES(?,?,?,?,?,?,?,?)""",
        (key, fen, json.dumps(line), themes, rating, source, now(), game_id),
    ).rowcount


def import_csv(stream):
    reader = csv.DictReader(stream)
    if not {"PuzzleId", "FEN", "Moves", "Rating", "Themes"} <= set(reader.fieldnames or []):
        raise ValueError("Нужен CSV Lichess с колонками PuzzleId, FEN, Moves, Rating, Themes")
    count = skipped = duplicate = 0
    with db() as conn:
        for r in reader:
            try:
                line = r["Moves"].split()
                validate_line(r["FEN"], line)
                if len(line) < 2 or not r["PuzzleId"]:
                    raise ValueError()
                board = chess.Board(r["FEN"])
                board.push_uci(line[0])  # Lichess stores the opponent setup move first.
                added = insert(
                    conn,
                    "lichess:" + r["PuzzleId"],
                    board.fen(),
                    line[1:],
                    r["Themes"],
                    int(r["Rating"]),
                    "lichess",
                )
                count += added
                duplicate += 1 - added
            except (ValueError, TypeError, AttributeError):
                skipped += 1
    return {"added": count, "skipped": skipped, "duplicates": duplicate}


def from_errors(username, theme="", selection=None):
    if not username:
        raise ValueError("Укажите своё шахматное имя в настройках")
    matches = rows(
        """SELECT m.fen,r.*,m.side,m.uci FROM reviews r JOIN moves m USING(game_id,ply)
        JOIN games g ON g.id=r.game_id WHERE (r.loss>=5 OR r.cpl_loss>=70) AND
        ((m.side='white' AND g.white=? COLLATE NOCASE) OR (m.side='black' AND g.black=? COLLATE NOCASE))""",
        (username, username),
    )
    unlock = (datetime.now(timezone.utc) + timedelta(days=settings().quarantine_days)).isoformat()
    count = 0
    with db() as conn:
        from app.services.analytics import selected_games

        selected = (
            {g["id"] for g in selected_games(conn, username, **selection)}
            if selection is not None
            else None
        )
        for m in matches:
            tags = json.loads(m["allowed_motifs"]) + json.loads(m["missed_motifs"])
            if (selected is not None and m["game_id"] not in selected) or (theme and theme not in tags):
                continue
            line = json.loads(m["pv"])[:5]
            if line and line[0] != m["uci"]:
                added = insert(
                    conn,
                    f"game:{m['game_id']}:{m['ply']}",
                    m["fen"],
                    line,
                    " · ".join(tags) or m["label"],
                    None,
                    "personal",
                    m["game_id"],
                )
                count += added
                conn.execute(
                    """UPDATE puzzles SET themes=?,played_uci=?,refutation_pv=?,
                    unlock_at=CASE WHEN ? THEN ? ELSE unlock_at END,due=CASE WHEN ? THEN ? ELSE due END
                    WHERE external_id=?""",
                    (
                        " · ".join(tags) or m["label"],
                        m["uci"],
                        m["refutation_pv"],
                        added,
                        unlock,
                        added,
                        unlock,
                        f"game:{m['game_id']}:{m['ply']}",
                    ),
                )
    return {"added": count}


PUBLIC = "id,fen,themes,rating,source,game_id,prompt"


def pool(source="", theme="", min_rating=None, max_rating=None, ignore_quarantine=False):
    parts, args = [], []
    if source:
        parts.append("source=?")
        args.append(source)
    if theme:
        parts.append("instr(lower(themes),lower(?))>0")
        args.append(theme)
    if min_rating is not None:
        parts.append("rating>=?")
        args.append(min_rating)
    if max_rating is not None:
        parts.append("rating<=?")
        args.append(max_rating)
    if not ignore_quarantine:
        parts.append("(unlock_at IS NULL OR unlock_at<=?)")
        args.append(now())
    return " AND ".join(parts) or "1", args


def next_puzzle(
    source="", theme="", min_rating=None, max_rating=None, ignore_quarantine=False, set_id=None
):
    if set_id:
        entry = one("SELECT * FROM woodpecker_sets WHERE id=?", (set_id,))
        if not entry:
            raise KeyError("Набор не найден")
        ids = json.loads(entry["puzzle_ids"])
        return {
            **one(f"SELECT {PUBLIC} FROM puzzles WHERE id=?", (ids[entry["cursor"]],)),
            "round": entry["round"],
            "cursor": entry["cursor"],
            "size": len(ids),
        }
    where, args = pool(source, theme, min_rating, max_rating, ignore_quarantine)
    return one(
        f"SELECT {PUBLIC} FROM puzzles WHERE {where} AND (due<=? OR (? AND card IS NULL AND unlock_at IS NOT NULL)) ORDER BY due,id LIMIT 1",
        (*args, now(), ignore_quarantine),
    )


def create_set(body):
    where, args = pool(
        body.source, body.theme, body.min_rating, body.max_rating, body.ignore_quarantine
    )
    with db() as conn:
        ids = [
            r[0]
            for r in conn.execute(
                f"SELECT id FROM puzzles WHERE {where} ORDER BY random() LIMIT ?", (*args, body.count)
            )
        ]
        if len(ids) < body.count:
            raise ValueError(f"Доступно задач: {len(ids)}. Уменьшите размер набора.")
        return {
            "id": conn.execute(
                "INSERT INTO woodpecker_sets(name,puzzle_ids,started) VALUES(?,?,?)",
                (body.name, json.dumps(ids), now()),
            ).lastrowid
        }


def attempt(puzzle_id, moves, ignore_quarantine=False, set_id=None, round_number=None):
    # The full submitted prefix is replayed on every request. Solutions stay server-side.
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM puzzles WHERE id=?", (puzzle_id,)).fetchone()
        if not row:
            raise KeyError("Задача не найдена")
        entry = None
        if set_id:
            entry = conn.execute("SELECT * FROM woodpecker_sets WHERE id=?", (set_id,)).fetchone()
            if not entry:
                raise KeyError("Набор не найден")
            ids = json.loads(entry["puzzle_ids"])
            if ids[entry["cursor"]] != puzzle_id or entry["round"] != round_number:
                raise ValueError("Очередь набора изменилась")
        elif row["due"] > now() and not (
            ignore_quarantine and row["unlock_at"] and row["card"] is None
        ):
            raise ValueError("Попытка уже учтена")
        line = json.loads(row["line"])
        if not moves or len(moves) % 2 != 1 or moves[:-1] != line[: len(moves) - 1]:
            raise ValueError("Некорректная последовательность ходов")
        board = chess.Board(row["fen"])
        for uci in moves:
            parsed = chess.Move.from_uci(uci)
            if parsed not in board.legal_moves:
                raise ValueError("Нелегальный ход задачи")
            board.push(parsed)
        alternate_mate = board.is_checkmate()
        correct = moves == line[: len(moves)] or alternate_mate
        reply = line[len(moves)] if correct and not alternate_mate and len(moves) < len(line) else None
        finished = alternate_mate or not correct or len(moves) + int(reply is not None) >= len(line)
        due = None
        if finished and entry:
            cursor = entry["cursor"] + 1
            elapsed = (
                datetime.now(timezone.utc) - datetime.fromisoformat(entry["started"])
            ).total_seconds()
            if cursor == len(ids):
                conn.execute(
                    "INSERT INTO woodpecker_rounds VALUES(?,?,?,?)",
                    (set_id, entry["round"], elapsed, now()),
                )
                conn.execute(
                    "UPDATE woodpecker_sets SET cursor=0,round=round+1,started=?,round_seconds=0,last_seconds=? WHERE id=?",
                    (now(), elapsed, set_id),
                )
            else:
                conn.execute(
                    "UPDATE woodpecker_sets SET cursor=?,round_seconds=? WHERE id=?",
                    (cursor, elapsed, set_id),
                )
        elif finished:
            card = Card.from_json(row["card"]) if row["card"] else Card()
            card, _ = scheduler.review_card(card, Rating.Good if correct else Rating.Again)
            due = card.due.isoformat()
            conn.execute("UPDATE puzzles SET card=?,due=? WHERE id=?", (card.to_json(), due, puzzle_id))
        if finished:
            from app.services.skill_graph import record_puzzle
            ref = (f"puzzle:personal:{puzzle_id}:set:{set_id}:{round_number}:{entry['cursor']}"
                   if entry else f"puzzle:personal:{puzzle_id}:attempt:{due}")
            record_puzzle(conn,row,ref,correct)
        board = chess.Board(row["fen"])
        solution = board.variation_san([chess.Move.from_uci(m) for m in line]) if finished else None
        return {
            "played_uci": row["played_uci"] if finished else None,
            "refutation_pv": json.loads(row["refutation_pv"] or "[]") if finished else [],
            "explanation": row["explanation"] if finished else None,
            "correct": correct,
            "reply": reply,
            "finished": finished,
            "solution": solution,
            "due": due,
        }
