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


@contextmanager
def library_db():
    """Isolated content-library connection; never attaches the personal DB."""
    with db("library.sqlite3") as connection:
        connection.execute("PRAGMA journal_mode=WAL")
        yield connection


def migrate():
    with db() as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("BEGIN IMMEDIATE")
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version > 18:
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
        if 0 < version < 7:
            migration = "v6.sql" if version < 6 else "v7.sql"
            if version < 6:
                statements = (directory / "v6.sql").read_text("utf-8").split(";")
                statements += (directory / "v7.sql").read_text("utf-8").split(";")
            else:
                statements = (directory / migration).read_text("utf-8").split(";")
            for statement in statements:
                statement = statement.strip()
                if not statement:
                    continue
                parts = statement.split()
                if len(parts) >= 6 and parts[0].upper() == "ALTER" and parts[3].upper() == "ADD":
                    table, column = parts[2], parts[5]
                    present = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
                    if column in present:
                        continue
                conn.execute(statement)
        elif version == 0:
            for statement in (directory / "v7.sql").read_text("utf-8").split(";"):
                statement = statement.strip()
                if not statement:
                    continue
                parts = statement.split()
                if len(parts) >= 6 and parts[0].upper() == "ALTER" and parts[3].upper() == "ADD":
                    table, column = parts[2], parts[5]
                    present = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
                    if column in present:
                        continue
                conn.execute(statement)
        if version < 8:
            for statement in (directory / "v8.sql").read_text("utf-8").split(";"):
                if statement.strip():
                    conn.execute(statement)
            conn.execute("PRAGMA user_version=8")
        if version < 9:
            for statement in (directory / "v9.sql").read_text("utf-8").split(";"):
                if statement.strip():
                    conn.execute(statement)
        if version < 10:
            for statement in (directory / "v10.sql").read_text("utf-8").split(";"):
                if statement.strip():
                    conn.execute(statement)
        if version < 11:
            for statement in (directory / "v11.sql").read_text("utf-8").split(";"):
                if statement.strip():
                    conn.execute(statement)
        if version < 12:
            for statement in (directory / "v12.sql").read_text("utf-8").split(";"):
                if statement.strip():
                    conn.execute(statement)
        if version < 13:
            # Some old migration tests/recovery paths may already have the new review columns.
            for statement in (directory / "v13.sql").read_text("utf-8").split(";"):
                statement = statement.strip()
                if not statement:
                    continue
                if statement.startswith("ALTER TABLE reviews ADD COLUMN"):
                    column = statement.split()[5]
                    if column in {row[1] for row in conn.execute("PRAGMA table_info(reviews)")}:
                        continue
                conn.execute(statement)
        if version < 14:
            for statement in (directory / "v14.sql").read_text("utf-8").split(";"):
                if statement.strip():
                    conn.execute(statement)
        if version < 15:
            for statement in (directory / "v15.sql").read_text("utf-8").split(";"):
                if statement.strip():
                    if statement.strip().startswith("ALTER TABLE sparring_runs") and "bot_kind" in {r[1] for r in conn.execute("PRAGMA table_info(sparring_runs)")}:
                        continue
                    conn.execute(statement)
        if version < 16:
            for statement in (directory / "v16.sql").read_text("utf-8").split(";"):
                if statement.strip():
                    conn.execute(statement)
            from app.services.skill_taxonomy import seed as seed_skills
            seed_skills(conn)
        if version < 17:
            for statement in (directory / "v17.sql").read_text("utf-8").split(";"):
                if statement.strip():
                    conn.execute(statement)
        if version < 18:
            for statement in (directory / "v18.sql").read_text("utf-8").split(";"):
                if statement.strip():
                    conn.execute(statement)
            from app.services.opening_intelligence import sync_studies_to_graph
            sync_studies_to_graph(conn)
        conn.execute("UPDATE refinement_queue SET status='pending' WHERE status='running'")
        from app.services.sparring import seed

        seed(conn)
        conn.execute("UPDATE jobs SET status='interrupted' WHERE status='running'")

    with library_db() as library:
        library.execute("BEGIN IMMEDIATE")
        version = library.execute("PRAGMA user_version").fetchone()[0]
        if version > 5:
            raise RuntimeError("Требуется более новая версия библиотеки ChessLab")
        if version == 1 and "loaded" not in {r[1] for r in library.execute("PRAGMA table_info(content_packs)")}:
            library.execute("ALTER TABLE content_packs ADD COLUMN loaded TEXT")
        if version < 2:
            for statement in (Path(__file__).parent / "library.sql").read_text("utf-8").split(";"):
                if statement.strip():
                    library.execute(statement)
        if version < 3:
            for statement in (Path(__file__).parent / "library_v3.sql").read_text("utf-8").split(";"):
                if statement.strip():
                    library.execute(statement)
        if version < 4:
            for statement in (Path(__file__).parent / "library_v4.sql").read_text("utf-8").split(";"):
                if statement.strip():
                    library.execute(statement)
        if version < 5:
            for statement in (Path(__file__).parent / "library_v5.sql").read_text("utf-8").split(";"):
                if statement.strip():
                    library.execute(statement)
        from app.services.opening_intelligence import seed_catalog
        seed_catalog(library)
        from app.services.seed_loader import load_all

        load_all(library)

    # Recover generated cards from older libraries before removing their old copies.
    with db() as conn:
        conn.execute("ATTACH DATABASE ? AS content", (str(data_dir() / "library.sqlite3"),))
        for table,kind in (("exchange_drills","exchange"),("blunder_drills","blunder"),("prophylaxis_drills","prophylaxis")):
            for row in conn.execute(f"SELECT * FROM content.{table} WHERE source IN ('personal','coach')").fetchall():
                keys=[k for k in row.keys() if k!="id"]
                conn.execute(f"INSERT OR IGNORE INTO own_{table}({','.join(keys)}) VALUES({','.join('?' for _ in keys)})",tuple(row[k] for k in keys))
                new_id=conn.execute(f"SELECT id FROM own_{table} WHERE slug=?",(row["slug"],)).fetchone()[0]
                conn.execute("UPDATE OR IGNORE library_progress SET item_id=? WHERE item_type=? AND item_id=?",(-new_id,kind,row["id"]))
                conn.execute(f"DELETE FROM content.{table} WHERE id=?",(row["id"],))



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


@contextmanager
def drill_db():
    """Read built-in and personal cards together. Negative IDs identify personal cards."""
    with db() as conn:
        conn.execute("ATTACH DATABASE ? AS content", (str(data_dir() / "library.sqlite3"),))
        for table in ("exchange_drills","blunder_drills","prophylaxis_drills","endgame_lessons"):
            columns=",".join(r[1] for r in conn.execute(f"PRAGMA main.table_info(own_{table})") if r[1]!="id")
            conn.execute(f"CREATE TEMP VIEW {table} AS SELECT id,{columns} FROM content.{table} UNION ALL SELECT -id,{columns} FROM main.own_{table}")
        yield conn
