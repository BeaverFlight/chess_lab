import asyncio
import json

import chess

from app.db.database import db, migrate
from app.engine.eval_cache import ReviewCache, cached, legacy_key, position_parts
from app.engine.jobs import group_openings


class Engine:
    def __init__(self, threads=7, hash_mb=1024):
        self.identity = json.dumps([{"name": "test"}, "/stockfish", 100, 200, threads, hash_mb], sort_keys=True)
        self.cache_identity = json.dumps(json.loads(self.identity)[:4], sort_keys=True)
        self.calls = 0

    async def evaluate(self, board, depth, multipv, **kwargs):
        self.calls += 1
        lines = [{"depth": depth, "cp": i, "pv": []} for i in range(multipv)]
        return {**lines[0], "top_lines": lines}


def test_depth_resources_and_local_cache(client, monkeypatch):
    import app.engine.eval_cache as module

    async def run():
        first, second = Engine(), Engine(2, 512)
        board = chess.Board()
        await cached(first, board, 16, 3)
        local = ReviewCache()
        result = await cached(second, board, 10, 2, local=local)
        assert result["depth"] == 16 and len(result["top_lines"]) == 2
        assert second.calls == 0
        with monkeypatch.context() as patch:
            def no_sql(*args, **kwargs):
                raise AssertionError("local hit must not query SQLite")
            patch.setattr(module, "one", no_sql)
            await cached(second, board, 12, 3, local=local)
        await cached(second, board, 17, 3, local=local)
        assert second.calls == 1

    asyncio.run(run())


def test_position_history_and_clock():
    board = chess.Board()
    other = chess.Board(board.fen().rsplit(" ", 1)[0] + " 42")
    assert position_parts(board)[0] == position_parts(other)[0]
    other.halfmove_clock = 1
    assert position_parts(board)[0] != position_parts(other)[0]
    for san in ("Nf3", "Nf6", "Ng1", "Ng8"):
        board.push_san(san)
    assert position_parts(board)[0] != position_parts(chess.Board(board.fen()))[0]
    a, b = chess.Board(), chess.Board()
    for san in ("Nf3", "Nf6", "d4", "d5"):
        a.push_san(san)
    for san in ("d4", "d5", "Nf3", "Nf6"):
        b.push_san(san)
    # Same pieces but different halfmove clocks/history: no unsafe reuse.
    assert a.board_fen() == b.board_fen()
    assert position_parts(a)[0] != position_parts(b)[0]


def test_legacy_migration_and_promotion(client):
    old, new = Engine(), Engine(2, 512)
    board = chess.Board()
    value = asyncio.run(old.evaluate(board, 16, 3))
    key = legacy_key(old.identity, board, 16, 3, [])
    with db() as conn:
        conn.execute("DROP TABLE eval_cache_v2")
        conn.execute("PRAGMA user_version=10")
        conn.execute("INSERT INTO eval_cache VALUES(?,?)", (key, json.dumps(value)))
        conn.execute("INSERT INTO jobs(status,total,telemetry) VALUES('complete',1,?)",
                     (json.dumps({"settings": {"threads": 7, "hash_mb": 1024,
                                               "quick_depth": 10, "deep_depth": 16}}),))
    migrate()
    migrate()
    result = asyncio.run(cached(new, board, 10, 2))
    assert new.calls == 0 and result["depth"] == 16
    with db() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 12
        assert conn.execute("SELECT count(*) FROM eval_cache").fetchone()[0] == 1
        assert conn.execute("SELECT count(*) FROM eval_cache_v2").fetchone()[0] == 1


def test_group_openings(client):
    from conftest import PGN
    for i, moves in enumerate(("1. e4 c5 2. Nf3 *", "1. d4 d5 *", "1. e4 c5 2. Nc3 *")):
        pgn = PGN.split("1. f3")[0].replace('0-1', '*').replace('Учебная', str(i)) + moves
        client.post("/api/games/import", json={"pgn": pgn}).raise_for_status()
    order = group_openings([1, 2, 3])
    assert set(order) == {1, 2, 3}
    assert abs(order.index(1) - order.index(3)) == 1
