"""Repeatable benchmark workload; cold runs never read or write evaluation cache."""
import asyncio
import json
import time

import chess
from pydantic import BaseModel, Field
from typing import Literal

from app.db.database import db, rows
from app.engine.eval_cache import cached
from app.engine.scheduler import engine_session, P3, budget

# Legal move sequences yield verified FENs, independent of imported games.
OPENINGS = (
    "", "e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6 O-O Be7",
    "d4 Nf6 c4 g6 Nc3 Bg7 e4 d6 Nf3 O-O Be2 e5 O-O Nc6 d5 Ne7 Ne1 Nd7 Be3 f5 f3 f4 Bf2 g5 Rc1 Ng6 c5 Nf6 cxd6 cxd6 Nb5",
    "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6",
    "e4 e5 Nf3 Nc6 Bc4 Nf6 Ng5 d5 exd5 Na5",
    "d4 d5 c4 e6 Nc3 Nf6 Bg5 Be7 e3 O-O Nf3",
    "e4 e6 d4 d5 e5 c5 c3 Nc6 Nf3 Qb6",
    "e4 e5 f4 exf4 Nf3 g5 h4 g4 Ne5",
)
ENDGAMES = (
    "8/8/4k3/8/3K4/8/1Q6/8 w - - 0 1",
    "8/5pk1/6p1/8/8/6P1/5PK1/R6r w - - 0 1",
    "8/8/4k3/3p4/3P4/4K3/8/8 w - - 0 1",
    "8/5pk1/6p1/8/3N4/6P1/5PK1/8 b - - 0 1",
)


def positions():
    result = []
    for line in OPENINGS:
        board = chess.Board()
        for move in line.split():
            board.push_san(move)
        result.append(board.fen())
    result.extend(ENDGAMES)
    assert len(result)==12 and all(chess.Board(fen).is_valid() for fen in result)
    return result


class BenchmarkRequest(BaseModel):
    name: str = Field("Stockfish",max_length=100)
    workers: int = Field(1,ge=1,le=4)
    threads_per_worker: int = Field(1,ge=1,le=8)
    hash_mb_per_worker: int = Field(64,ge=16,le=1024)
    depth: int = Field(12,ge=2,le=24)
    multipv: int = Field(2,ge=1,le=5)
    cache_mode: Literal["cold","warm"] = "cold"
    sample_size: int = Field(12,ge=1,le=12)


def history():
    result = rows("SELECT * FROM engine_benchmarks ORDER BY id DESC")
    for row in result:
        row["config"] = json.loads(row.pop("config_json"))
        row["details"] = json.loads(row.pop("details_json"))
    return result


async def run(scheduler,config,request,emit=lambda value:None):
    if scheduler.benchmark_config is not None:
        raise ValueError("Бенчмарк уже выполняется")
    cfg = config.model_copy(update={"workers":request.workers,"threads":request.threads_per_worker,
                                    "hash_mb":request.hash_mb_per_worker})
    workers,threads,limit = budget(cfg)
    if workers != request.workers or threads != request.threads_per_worker:
        raise ValueError("Конфигурация превышает бюджет потоков с резервом P0")
    scheduler.benchmark_config = cfg
    tasks = []
    details = []
    engine_id = ""
    started = time.perf_counter()
    async def worker(index):
        nonlocal engine_id
        async with engine_session(cfg,P3,affinity=("benchmark",index),scheduler=scheduler) as engine:
            engine_id = engine.cache_identity
            for n,fen in samples:
                board = chess.Board(fen)
                source = "engine"
                def observe(event):
                    nonlocal source
                    if event.get("source") == "cache":
                        source = "cache"
                t = time.perf_counter()
                if request.cache_mode == "cold":
                    value = await engine.clear_and_evaluate(board,request.depth,request.multipv)
                else:
                    value = await cached(engine,board,request.depth,request.multipv,observe=observe,strict_depth=True,origin="benchmark")
                trace = value.get("iterations",[])
                last = trace[-1] if trace and source != "cache" else {}
                details.append(dict(index=n,fen=fen,source=source,depth=value["depth"],
                                    elapsed_ms=round((time.perf_counter()-t)*1000),
                                    nodes=last.get("nodes"),nps=last.get("nps")))
                emit({"done":len(details),"total":request.sample_size})
    try:
        samples = iter(enumerate(positions()[:request.sample_size]))
        await scheduler.configure(cfg)
        tasks = [asyncio.create_task(worker(i)) for i in range(min(workers,request.sample_size))]
        await asyncio.gather(*tasks)
        elapsed = max(1,round((time.perf_counter()-started)*1000))
        nps = [d["nps"] for d in details if d["nps"] is not None]
        with db() as conn:
            id = conn.execute("INSERT INTO engine_benchmarks(name,engine_id,config_json,cache_mode,sample_size,"
                "total_time_ms,avg_nps,positions_per_min,details_json) VALUES(?,?,?,?,?,?,?,?,?)",
                (request.name,engine_id,json.dumps(request.model_dump()|{"effective_threads":threads,"budget":limit}),
                 request.cache_mode,len(details),elapsed,sum(nps)/len(nps) if nps else 0,
                 len(details)*60000/elapsed,json.dumps(sorted(details,key=lambda d:d["index"])))).lastrowid
        return next(item for item in history() if item["id"]==id)
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)
        scheduler.benchmark_config = None
