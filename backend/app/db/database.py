import sqlite3
from contextlib import contextmanager
from pathlib import Path

from app.config import data_dir


@contextmanager
def db():
    connection = sqlite3.connect(data_dir() / "chesslab.sqlite3", timeout=20)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def migrate():
    with db() as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("BEGIN IMMEDIATE")
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version > 4:
            raise RuntimeError("Требуется более новая версия ChessLab")
        directory = Path(__file__).parent
        if version == 0:
            script = (directory / "schema.sql").read_text("utf-8")
        else:
            if version == 1:
                conn.execute("ALTER TABLE studies ADD COLUMN book TEXT NOT NULL DEFAULT ''")
            script = (directory / "v3.sql").read_text("utf-8") if version < 3 else ""
        for statement in script.split(";"):
            if statement.strip():
                conn.execute(statement)
        if version in (1, 2):
            import io

            import chess.pgn

            for row in conn.execute("SELECT id,pgn FROM games"):
                headers = chess.pgn.read_headers(io.StringIO(row["pgn"])) or {}
                ratings = [
                    int(headers[k]) if headers.get(k, "").isdigit() else None
                    for k in ("WhiteElo", "BlackElo")
                ]
                last = conn.execute(
                    "SELECT fen,uci FROM moves WHERE game_id=? ORDER BY ply DESC LIMIT 1", (row["id"],)
                ).fetchone()
                end_key = None
                if last:
                    board = chess.Board(last["fen"])
                    board.push_uci(last["uci"])
                    end_key = " ".join(board.fen().split()[:4])
                conn.execute(
                    "UPDATE games SET white_elo=?,black_elo=?,termination=?,end_key=? WHERE id=?",
                    (*ratings, headers.get("Termination", ""), end_key, row["id"]),
                )
        if version in (1, 2, 3):
            conn.execute("ALTER TABLE jobs ADD COLUMN telemetry TEXT")
            conn.execute("PRAGMA user_version=4")
        from app.services.sparring import seed

        seed(conn)
        conn.execute("UPDATE jobs SET status='interrupted' WHERE status='running'")


def rows(sql, params=()):
    with db() as conn:
        return [dict(r) for r in conn.execute(sql, params)]


def one(sql, params=()):
    with db() as conn:
        row = conn.execute(sql, params).fetchone()
        return dict(row) if row else None


def required(sql, params=()):
    result = one(sql, params)
    if result is None:
        raise KeyError("Запись не найдена")
    return result
