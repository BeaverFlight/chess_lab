import sqlite3
from pathlib import Path

import chess
from app.db.database import db, migrate


def test_migrate_existing_collection(tmp_path, monkeypatch):
    monkeypatch.setenv("CHESSLAB_DATA", str(tmp_path))
    sql = (Path(__file__).parent / "fixtures/v2.sql").read_text()
    with sqlite3.connect(tmp_path / "chesslab.sqlite3") as c:
        c.executescript(sql)
        c.execute("""INSERT INTO games(fingerprint,white,black,result,played,opening,eco,control,category,start_fen,pgn,reviewed)
                     VALUES('abc','A','B','*','2020','','','','','','[WhiteElo "1500"]',1)""")
        c.execute(
            "INSERT INTO moves VALUES(1,1,'white','e4','e2e4',?,'p','Дебют',NULL,NULL)",
            (chess.STARTING_FEN,),
        )
        c.execute("INSERT INTO reviews VALUES(1,1,40,NULL,'e2e4','[]',0,100,'Точно','[]')")
        c.execute("INSERT INTO jobs(status,total) VALUES('running',2)")
    migrate()
    migrate()
    with db() as c:
        assert c.execute("PRAGMA user_version").fetchone()[0] == 11
        assert tuple(c.execute("SELECT white_elo,ply_count,reviewed FROM games").fetchone()) == (
            1500,
            1,
            0,
        )
        assert c.execute("SELECT count(*) FROM reviews").fetchone()[0] == 1
        assert c.execute("SELECT status FROM jobs").fetchone()[0] == "interrupted"
        assert c.execute("SELECT count(*) FROM sparring_positions").fetchone()[0] == 11
