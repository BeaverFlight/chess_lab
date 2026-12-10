import sqlite3
from contextlib import contextmanager
from pathlib import Path

from app.config import data_dir


@contextmanager
def db(filename="chesslab.sqlite3"):
    connection = sqlite3.connect(data_dir() / filename, timeout=20)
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
        if version > 5:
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
        if version < 5:
            for statement in (directory / "v5.sql").read_text("utf-8").split(";"):
                if statement.strip():
                    conn.execute(statement)
        from app.services.sparring import seed

        seed(conn)
        conn.execute("UPDATE jobs SET status='interrupted' WHERE status='running'")

    with db("library.sqlite3") as library:
        library.execute("PRAGMA journal_mode=WAL")
        library.execute("BEGIN IMMEDIATE")
        version = library.execute("PRAGMA user_version").fetchone()[0]
        if version > 1:
            raise RuntimeError("Требуется более новая версия библиотеки ChessLab")
        if not version:
            library.execute("CREATE TABLE content_packs(name TEXT PRIMARY KEY, version INTEGER NOT NULL)")
            library.execute("PRAGMA user_version=1")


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
