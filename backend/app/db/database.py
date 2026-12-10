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
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version > 2:
            raise RuntimeError("Требуется более новая версия ChessLab")
        if version == 0:
            conn.executescript(Path(__file__).with_name("schema.sql").read_text("utf-8"))
        elif version == 1:
            conn.execute("ALTER TABLE studies ADD COLUMN book TEXT NOT NULL DEFAULT ''")
            conn.execute("PRAGMA user_version=2")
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
