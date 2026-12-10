import asyncio

import chess
import chess.engine
import pytest

from app.db.database import db
from app.engine.eval_cache import ReviewCache, cached, position_parts, pv_hint
from app.engine.uci_manager import CompletedIteration


def info(depth, rank, san, **extra):
    board = chess.Board()
    return {"depth": depth, "multipv": rank,
            "score": chess.engine.PovScore(chess.engine.Cp(15), chess.WHITE),
            "pv": [board.parse_san(san)], **extra}


def test_complete_multipv_iteration_only():
    t = CompletedIteration(chess.Board(), 2)
    assert t.feed(info(10, 1, "e4")) is None
    assert t.feed(info(10, 2, "d4"))["depth"] == 10
    t.feed(info(11, 1, "Nf3"))
    assert t.best["depth"] == 10
    assert t.feed(info(11, 2, "e4", lowerbound=True)) is None
    assert t.best["depth"] == 10
    t.feed(info(12, 1, "e4"))
    assert t.feed(info(11, 2, "d4")) is None
    t.feed(info(13, 1, "e4"))
    assert t.feed(info(13, 2, "e4")) is None
    t.feed(info(14, 1, "d4"))
    assert t.feed(info(14, 2, "e4"))["depth"] == 14


def value(depth):
    line = {"depth": depth, "cp": 15, "mate": None, "pv": ["e2e4", "c7c5", "g1f3"], "san": ""}
    return {**line, "top_lines": [line], "snapshot_complete": True}


class Engine:
    identity = "v12-test"

    def __init__(self, depths):
        self.depths = iter(depths)
        self.calls = 0

    async def evaluate(self, board, depth, multipv, **kwargs):
        self.calls += 1
        await asyncio.sleep(0)
        return value(next(self.depths))


def test_partial_retry_and_pv_hint(client):
    async def run():
        board = chess.Board()
        engine = Engine([11, 14])
        local = ReviewCache(legacy_enabled=False, retry_limit=1)
        result = await cached(engine, board, 16, time_limit=1, local=local)
        assert result["depth"] == 14 and engine.calls == 2
        assert (await cached(engine, board, 16, time_limit=1, local=local))["depth"] == 14
        assert engine.calls == 2
        other = Engine([16])
        assert (await cached(other, board, 12))["depth"] == 14
        assert other.calls == 0
        child = board.copy()
        child.push_uci("e2e4")
        hint = pv_hint(engine.identity, position_parts(child)[0])
        assert hint["root_depth"] == 14 and hint["pv"][0] == "c7c5"
        assert (await cached(other, child, 16))["depth"] == 16
        assert other.calls == 1
    asyncio.run(run())


def test_singleflight(client):
    async def run():
        a, b = Engine([12]), Engine([12])
        x, y = await asyncio.gather(cached(a, chess.Board(), 12), cached(b, chess.Board(), 12))
        assert x == y and a.calls + b.calls == 1
    asyncio.run(run())


def test_interrupted_iteration_checkpoint(client):
    class Interrupted:
        identity = "interrupted"
        supports_iteration_callback = True

        async def evaluate(self, board, depth, multipv, on_iteration=None, **kwargs):
            on_iteration(value(9))
            raise asyncio.CancelledError

    async def run():
        with pytest.raises(asyncio.CancelledError):
            await cached(Interrupted(), chess.Board(), 16)
        result = await cached(Interrupted(), chess.Board(), 8)
        assert result["depth"] == 9
    asyncio.run(run())


def test_legacy_archive_switch(client, monkeypatch):
    import app.engine.eval_cache as cache
    def fail(*args):
        raise AssertionError("legacy lookup must be disabled")
    monkeypatch.setattr(cache, "legacy_profiles", fail)
    result = asyncio.run(cached(Engine([10]), chess.Board(), 10, local=ReviewCache(legacy_enabled=False)))
    assert result["depth"] == 10
    with db() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 13



def test_retained_v11_pv_is_indexed_on_hit(client):
    import json

    board = chess.Board()
    old = value(14)
    old.pop("snapshot_complete")
    with db() as conn:
        conn.execute("INSERT INTO eval_cache_v2(engine_key,position_key,depth,multipv,value,engine_id,reversible_hash) VALUES(?,?,?,?,?,?,?)",
                     ("v12-test", position_parts(board)[0], 14, 1, json.dumps(old), "v12-test", position_parts(board)[0]))
    engine = Engine([])
    assert asyncio.run(cached(engine, board, 12))["depth"] == 14
    assert engine.calls == 0
    board.push_uci("e2e4")
    assert pv_hint(engine.identity, position_parts(board)[0])["pv"][0] == "c7c5"


def test_singleflight_waiter_cancel_does_not_cancel_owner(client):
    async def run():
        started, release = asyncio.Event(), asyncio.Event()

        class Slow(Engine):
            async def evaluate(self, board, depth, multipv, **kwargs):
                self.calls += 1
                started.set()
                await release.wait()
                return value(12)

        owner, other = Slow([]), Engine([])
        first = asyncio.create_task(cached(owner, chess.Board(), 12))
        await started.wait()
        second = asyncio.create_task(cached(other, chess.Board(), 12))
        await asyncio.sleep(0)
        second.cancel()
        with pytest.raises(asyncio.CancelledError):
            await second
        release.set()
        assert (await first)["depth"] == 12
        assert owner.calls == 1 and other.calls == 0
    asyncio.run(run())
