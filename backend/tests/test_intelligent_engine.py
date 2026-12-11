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


def test_scheduler_singleflight_and_recovery(monkeypatch):
    monkeypatch.setattr(jobs,"cpu_budget",lambda:4)
    opened,closed=[],[]
    @asynccontextmanager
    async def open_engine(*args):
        engine=object()
        opened.append(engine)
        try:
            yield engine
        finally:
            closed.append(engine)
    monkeypatch.setattr(UciEngine,"open",open_engine)
    async def scenario():
        scheduler=EngineScheduler()
        cfg=Settings(workers=1,threads=1,max_total_threads=3)
        started,release=asyncio.Event(),asyncio.Event()
        calls=[]
        async def work(e):
            calls.append(e)
            started.set()
            await release.wait()
            return e
        async def broken(e):
            raise RuntimeError("worker failure")
        async def identity(e):
            return e
        try:
            first=asyncio.create_task(scheduler.submit(cfg,work,P2,key="same"))
            await started.wait()
            second=asyncio.create_task(scheduler.submit(cfg,work,P2,key="same"))
            await asyncio.sleep(0)
            release.set()
            x,y=await asyncio.gather(first,second)
            assert x is y and len(calls)==1
            with pytest.raises(RuntimeError,match="worker failure"):
                await scheduler.submit(cfg,broken,P1)
            new=await scheduler.submit(cfg,identity,P1)
            assert new is not x and x in closed
            next_cfg=cfg.model_copy(update={"hash_mb":128})
            next_engine=await scheduler.submit(next_cfg,identity,P1)
            assert next_engine is not new and new in closed
            assert scheduler.status()["slots"][1]["hash_mb"]==128
        finally:
            await scheduler.close()
        assert set(opened)==set(closed)
    asyncio.run(scenario())


def test_native_scheduler_and_refinement(client,monkeypatch):
    import time
    from conftest import PGN
    path=os.getenv("STOCKFISH_PATH") or shutil.which("stockfish")
    if not path:
        pytest.skip("Нужен Stockfish")
    monkeypatch.setattr(jobs,"cpu_budget",lambda:4)
    cfg=client.get("/api/settings").json()
    client.put("/api/settings",json={**cfg,"engine_path":path,"max_total_threads":3,
                                     "workers":1,"threads":1}).raise_for_status()
    def live():
        response=client.get("/api/engine/live",params={"depth":4})
        events=[json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
        assert events[-1]["end"] and events[-2]["iterations"]
        return client.get("/api/engine/scheduler/status").json()["slots"][0]["runtime"]["pid"]
    first=live()
    assert live()==first
    client.post("/api/games/import",json={"pgn":PGN}).raise_for_status()
    client.post("/api/engine/jobs",json={"ids":[1],"mode":"fast"}).raise_for_status()
    response=client.get("/api/engine/jobs/1/events")
    end=[json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")][-1]
    assert end["status"]=="complete",end
    game=client.get("/api/games/1").json()
    assert game["moves"][0]["iterations_json"]
    item=client.post("/api/engine/refinement/enqueue",json={"game_id":1,"ply":1,"target_depth":4}).json()
    for _ in range(100):
        row=client.get("/api/engine/refinement/status?game_id=1&ply=1").json()[0]
        if row["status"] not in ("pending","running"):
            break
        time.sleep(.05)
    assert row["id"]==item["id"] and row["status"]=="done",row
    assert row["result"]["depth"]==4
    assert client.get("/api/engine/cache/stats").json()["protected"]>=1


def test_user_defined_profile_budgets():
    from app.engine.profiles import analysis_budget
    cfg=Settings(quick_depth=16,deep_depth=20,quick_multipv=2,deep_multipv=4,
                 fast_depth=9,fast_multipv=1,research_depth=25,research_multipv=5)
    for mode in (None,"standard","adaptive","diagnostic"):
        assert analysis_budget(cfg.model_copy(update={"analysis_mode":mode}))==(16,20,2,4)
    assert analysis_budget(cfg.model_copy(update={"analysis_mode":"fast"}))==(9,9,1,1)
    assert analysis_budget(cfg.model_copy(update={"analysis_mode":"research"}))==(25,25,5,5)


def test_adaptive_requires_positive_evidence():
    from app.engine.convergence import deeper_reason
    def value(gap=70,vol=10,switches=0,stable=12,depth=16):
        return dict(cp=50,mate=None,depth=depth,top_lines=[dict(cp=50,mate=None),dict(cp=50-gap,mate=None)],
                    stability=dict(score_volatility=vol,best_move_switches=switches,pv_stability_depth=stable))
    assert deeper_reason(value()) is None
    assert deeper_reason(value(switches=2,stable=12)) is None
    assert deeper_reason(value(switches=1,stable=15))=="recent_switch"
    assert deeper_reason(value(gap=120))=="critical_gap"
    assert deeper_reason(value(vol=40))=="volatility"
    assert deeper_reason(value(vol=40),volatility_cp=60) is None
    assert deeper_reason({"cp":0,"top_lines":[{"cp":0}]}) is None
    assert deeper_reason({"cp":1000,"top_lines":[]}) is None
    assert deeper_reason({"cp":0,"top_lines":[{"cp":0},{"cp":-60}]}) is None


def test_standard_profile_reaches_configured_depths(client,monkeypatch):
    from conftest import PGN
    from app.engine import evaluator
    from app.config import settings
    from app.db.database import rows
    calls=[]
    async def fake_cached(engine,board,depth,multipv,*args,**kw):
        calls.append((depth,multipv))
        lines=[dict(depth=depth,cp=0,mate=None,pv=[m.uci()],san=board.san(m))
               for m in list(board.legal_moves)[:multipv]]
        return dict(cp=0,mate=None,depth=depth,pv=lines[0]["pv"] if lines else [],
                    top_lines=lines,snapshot_complete=True)
    monkeypatch.setattr(evaluator,"cached",fake_cached)
    client.post("/api/games/import",json={"pgn":PGN}).raise_for_status()
    cfg=settings().model_copy(update={"analysis_mode":"standard","quick_depth":16,
                 "deep_depth":20,"quick_multipv":2,"deep_multipv":4,"refine_all":True})
    asyncio.run(evaluator.review(1,object(),cfg))
    assert set(calls)=={(16,2),(20,4)}
    assert calls.count((16,2))==calls.count((20,4))==8
    assert len(rows("SELECT * FROM reviews WHERE game_id=1"))==4


def test_batch_uses_saved_profile_and_resume_snapshot(client,monkeypatch):
    from conftest import PGN
    monkeypatch.setattr(jobs,"cpu_budget",lambda:4)
    class Engine:
        runtime={}
    @asynccontextmanager
    async def fake_open(*args):
        yield Engine()
    async def fake_review(game_id,engine,config,progress):
        from app.engine.profiles import analysis_budget
        assert analysis_budget(config)==(16,20,2,4)
        progress({"refinement_reason":"all"})
    monkeypatch.setattr(UciEngine,"open",fake_open)
    monkeypatch.setattr(jobs,"review",fake_review)
    cfg=client.get("/api/settings").json()
    cfg.update(quick_depth=16,deep_depth=20,quick_multipv=2,deep_multipv=4,max_total_threads=3)
    client.put("/api/settings",json=cfg).raise_for_status()
    client.post("/api/games/import",json={"pgn":PGN}).raise_for_status()
    id=client.post("/api/engine/jobs",json={"ids":[1],"mode":"standard"}).json()["id"]
    client.get(f"/api/engine/jobs/{id}/events").raise_for_status()
    job=client.get("/api/engine/jobs/latest").json()
    assert job["status"]=="complete",job
    s=job["telemetry"]["settings"]
    assert (s["quick_depth"],s["deep_depth"],s["quick_multipv"],s["deep_multipv"])==(16,20,2,4)
    assert job["telemetry"]["refinement_reasons"]=={"all":1}
    with db() as conn:
        conn.execute("UPDATE jobs SET status='interrupted',completed_ids='[]' WHERE id=?",(id,))
    client.put("/api/settings",json={**cfg,"quick_depth":10,"deep_depth":15,"deep_multipv":3}).raise_for_status()
    resumed=client.post("/api/engine/jobs",json={"resume_id":id,"mode":"adaptive"}).json()["id"]
    client.get(f"/api/engine/jobs/{resumed}/events").raise_for_status()
    job=client.get("/api/engine/jobs/latest").json()
    assert job["status"]=="complete",job
    assert job["telemetry"]["settings"]["analysis_mode"]=="standard"
