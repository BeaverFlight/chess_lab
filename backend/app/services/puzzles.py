import csv
import json
from datetime import datetime, timezone

import chess
from fsrs import Card, Rating, Scheduler

from app.db.database import db, one, rows

scheduler = Scheduler()


def now():
    return datetime.now(timezone.utc).isoformat()


def validate_line(fen, line):
    board = chess.Board(fen)
    if not board.is_valid() or not line:
        raise ValueError("Некорректная позиция или пустой вариант")
    for move in line:
        board.push_uci(move)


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
        """SELECT m.fen,r.*,m.side FROM reviews r JOIN moves m USING(game_id,ply)
        JOIN games g ON g.id=r.game_id WHERE (r.loss>=5 OR r.cpl_loss>=70) AND
        ((m.side='white' AND g.white=? COLLATE NOCASE) OR (m.side='black' AND g.black=? COLLATE NOCASE))""",
        (username, username),
    )
    count = 0
    with db() as conn:
        from app.services.analytics import selected_games
        selected = {g["id"] for g in selected_games(conn,username,**selection)} if selection is not None else None
        for m in matches:
            tags=json.loads(m["allowed_motifs"])+json.loads(m["missed_motifs"])
            if (selected is not None and m["game_id"] not in selected) or (theme and theme not in tags):
                continue
            line = json.loads(m["pv"])[:5]
            if line:
                count += insert(
                    conn,
                    f"game:{m['game_id']}:{m['ply']}",
                    m["fen"],
                    line,
                    " · ".join(tags) or m["label"],
                    None,
                    "personal",
                    m["game_id"],
                )
    return {"added": count}


def next_puzzle(source):
    return one(
        """SELECT id,fen,themes,rating,source,game_id FROM puzzles WHERE due<=?
                AND (?='' OR source=?) ORDER BY due,id LIMIT 1""",
        (now(), source, source),
    )


def attempt(puzzle_id, moves):
    # The full submitted prefix is replayed on every request. Solutions stay server-side.
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM puzzles WHERE id=?", (puzzle_id,)).fetchone()
        if not row:
            raise KeyError("Задача не найдена")
        if row["due"] > now():
            raise ValueError("Попытка уже учтена")
        line = json.loads(row["line"])
        if not moves or len(moves) % 2 != 1 or moves[:-1] != line[: len(moves) - 1]:
            raise ValueError("Некорректная последовательность ходов")
        board = chess.Board(row["fen"])
        for uci in moves:
            board.push_uci(uci)
        alternate_mate = board.is_checkmate()
        correct = moves == line[: len(moves)] or alternate_mate
        reply = line[len(moves)] if correct and not alternate_mate and len(moves) < len(line) else None
        finished = alternate_mate or not correct or len(moves) + int(reply is not None) >= len(line)
        due = None
        if finished:
            card = Card.from_json(row["card"]) if row["card"] else Card()
            card, _ = scheduler.review_card(card, Rating.Good if correct else Rating.Again)
            due = card.due.isoformat()
            conn.execute("UPDATE puzzles SET card=?,due=? WHERE id=?", (card.to_json(), due, puzzle_id))
        board = chess.Board(row["fen"])
        solution = board.variation_san([chess.Move.from_uci(m) for m in line]) if finished else None
        return {
            "correct": correct,
            "reply": reply,
            "finished": finished,
            "solution": solution,
            "due": due,
        }
