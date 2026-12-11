import asyncio
from contextlib import asynccontextmanager

from app.engine import jobs
from app.engine.evaluator import cached
from app.db.database import db
from conftest import PGN
import chess


def test_batch_snapshot_and_cpu_budget(client, monkeypatch):
    monkeypatch.setattr(jobs, "cpu_budget", lambda: 8)

    class Engine:
        runtime = {"pid": 123, "name": "Fake UCI", "threads": 7, "hash_mb": 64}

    @asynccontextmanager
    async def fake_open(path, threads, hash_mb):
        assert threads == 7
        yield Engine()

    async def fake_review(game_id, engine, config, progress):
        progress({"phase": "quick_before", "total_plies": 4, "done_plies": 0,
                  "target_depth": config.quick_depth, "search": {}})
        progress({"search_update": {"depth": 4, "nodes": 1024, "nps": 512}})
        progress({"done_plies": 4})

    monkeypatch.setattr(jobs.UciEngine, "open", fake_open)
    monkeypatch.setattr(jobs, "review", fake_review)
    client.post("/api/games/import", json={"pgn": PGN}).raise_for_status()
    cfg = client.get("/api/settings").json()
    client.put("/api/settings", json={**cfg, "threads": 7, "workers": 4, "max_total_threads": 8}).raise_for_status()
    client.post("/api/engine/jobs", json={"ids": [1]}).raise_for_status()
    client.get("/api/engine/jobs/1/events").raise_for_status()
    j = client.get("/api/engine/jobs/latest").json()
    assert j["status"] == "complete"
    t = j["telemetry"]
    assert t["settings"]["requested_workers"] == 4
    assert t["settings"]["workers"] == 1
    assert t["settings"]["threads"] == 7
    state = client.get("/api/engine/scheduler/status").json()
    assert state["total_threads"] == 8
    assert state["slots"][0]["threads"] == 1
    assert t["workers"][0]["engine"]["threads"] == 7
    assert t["saved_plies"] == t["total_plies"] == 4


def test_incomplete_search_is_not_cached(client):
    class Engine:
        identity = "test-engine"
        calls = 0

        async def evaluate(self, board, depth, multipv, **kwargs):
            self.calls += 1
            return {"depth": depth - 1, "top_lines": []}

    async def run():
        engine = Engine()
        await cached(engine, chess.Board(), 12, time_limit=1)
        await cached(engine, chess.Board(), 12, time_limit=1)
        assert engine.calls == 2

    asyncio.run(run())
    with db() as conn:
        assert conn.execute("SELECT count(*) FROM eval_cache").fetchone()[0] == 0
