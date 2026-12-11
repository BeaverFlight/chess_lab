import asyncio
import json
import os
import shutil
from contextlib import asynccontextmanager

import chess
import pytest

from app.config import Settings
from app.db.database import db
from app.engine import jobs
from app.engine.benchmark import BenchmarkRequest, positions, run
from app.engine.convergence import Convergence
from app.engine.eval_cache import cached, compact_cache
from app.engine.scheduler import EngineScheduler, P1, P2, P3
from app.engine.uci_manager import UciEngine


def test_scheduler_priorities_and_live_cancel(monkeypatch):
    monkeypatch.setattr(jobs,"cpu_budget",lambda:4)
    active = set()
    @asynccontextmanager
    async def open_engine(*args):
        yield object()
    monkeypatch.setattr(UciEngine,"open",open_engine)

    async def scenario():
        scheduler = EngineScheduler()
        cfg = Settings(workers=1,threads=2,max_total_threads=3)
        entered,release = asyncio.Event(),asyncio.Event()
        order=[]
        async def slow(engine):
            assert engine not in active
            active.add(engine)
            entered.set()
            try:
                await release.wait()
            finally:
                active.remove(engine)
        async def mark(engine,name):
            assert engine not in active
            order.append(name)
            return name
        try:
            batch=asyncio.create_task(scheduler.submit(cfg,slow,P2))
            await entered.wait()
            low=asyncio.create_task(scheduler.submit(cfg,lambda e:mark(e,"low"),P3))
            high=asyncio.create_task(scheduler.submit(cfg,lambda e:mark(e,"high"),P1))
            await asyncio.sleep(0)
            live_entered=asyncio.Event()
            async def old(e):
                live_entered.set()
                await asyncio.Event().wait()
            live=asyncio.create_task(scheduler.live(cfg,old))
            await live_entered.wait()
            assert await asyncio.wait_for(scheduler.live(cfg,lambda e:mark(e,"live")),1)=="live"
            with pytest.raises(asyncio.CancelledError):
                await live
            assert not batch.done()
            release.set()
            await asyncio.wait_for(asyncio.gather(batch,low,high),1)
            assert order==["live","high","low"]
            assert scheduler.status()["total_threads"]==3
        finally:
            await scheduler.close()
    asyncio.run(scenario())


def test_convergence():
    trace=Convergence()
    for depth,cp,move in [(10,20,"e2e4"),(11,30,"d2d4"),(12,25,"d2d4"),(13,28,"d2d4"),(14,29,"d2d4")]:
        trace.feed({"depth":depth,"cp":cp,"mate":None,"pv":[move],
            "top_lines":[{"cp":cp,"mate":None},{"cp":cp-10,"mate":None}]},{"time":depth/100})
    result=trace.export()
    assert [x["depth"] for x in result["iterations"]]==[10,11,12,14]
    assert result["stability"]["score_volatility"]==10
    assert result["stability"]["best_move_switches"]==1
    assert result["stability"]["pv_stability_depth"]==11


def test_strict_cache_and_compact(client):
    class Engine:
        identity="phase-e"
        calls=0
        async def evaluate(self,board,depth,multipv,**kw):
            self.calls+=1
            lines=[dict(depth=depth,cp=10,mate=None,pv=[m.uci()],san=board.san(m))
                   for m in list(board.legal_moves)[:multipv]]
            return {**lines[0],"top_lines":lines,"snapshot_complete":True}
    async def scenario():
        e=Engine()
        board=chess.Board()
        await cached(e,board,18,3)
        assert (await cached(e,board,12,2))["depth"]==18
        assert e.calls==1
        assert (await cached(e,board,12,2,strict_depth=True))["depth"]==12
        assert e.calls==2
        await cached(e,board,10,2,strict_depth=True)
        with db() as conn:
            conn.execute("UPDATE eval_cache_v2 SET keep_for_convergence=1 WHERE depth=10")
        assert compact_cache()["deleted"]==1
        with db() as conn:
            assert [r[0] for r in conn.execute("SELECT depth FROM eval_cache_v2 ORDER BY depth")]==[10,18]
    asyncio.run(scenario())


def test_benchmark_positions():
    assert len(positions())==12


def test_native_benchmark(client,monkeypatch):
    path=os.getenv("STOCKFISH_PATH") or shutil.which("stockfish")
    if not path:
        pytest.skip("Нужен Stockfish")
    monkeypatch.setattr(jobs,"cpu_budget",lambda:4)
    async def scenario():
        scheduler=EngineScheduler()
        cfg=Settings(engine_path=path,max_total_threads=3)
        try:
            result=await run(scheduler,cfg,BenchmarkRequest(sample_size=3,depth=4,cache_mode="cold"))
            assert result["sample_size"]==3 and result["positions_per_min"]>0
            assert result["avg_nps"]>0
            with db() as conn:
                assert conn.execute("SELECT count(*) FROM eval_cache_v2").fetchone()[0]==0
            await run(scheduler,cfg,BenchmarkRequest(sample_size=3,depth=4,cache_mode="warm"))
            second=await run(scheduler,cfg,BenchmarkRequest(sample_size=3,depth=4,cache_mode="warm"))
            assert all(d["source"]=="cache" for d in second["details"])
        finally:
            await scheduler.close()
    asyncio.run(scenario())
