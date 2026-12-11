import asyncio
import json

import chess
import chess.engine
from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse

from app.config import settings
from app.engine.eval_cache import cache_stats, compact_cache
from app.engine.profiles import analysis_budget
from app.engine import benchmark, refinement
from app.schemas.models import Batch, valid_fen

router = APIRouter(prefix="/engine")


def event(value):
    return "data: " + json.dumps(value, ensure_ascii=False) + "\n\n"


def stream(iterator):
    return StreamingResponse(
        iterator,
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/live")
async def live(
    request: Request,
    fen: str = chess.STARTING_FEN,
    start_fen: str | None = None,
    moves: list[str] = Query(default=[]),
    show_threat: bool = False,
    depth: int | None = Query(None, ge=1, le=32),
):
    board = chess.Board(valid_fen(start_fen or (chess.STARTING_FEN if moves and any(moves) else fen)))
    for uci in " ".join(moves).split():
        move = chess.Move.from_uci(uci)
        if move not in board.legal_moves:
            raise ValueError("Нелегальный ход в истории позиции")
        board.push(move)

    config = settings()
    target = depth if depth is not None else (config.live_depth or config.deep_depth)

    async def feed():
        try:
            async for update in request.app.state.live.stream(board, config, target, show_threat):
                yield event(update)
        except (ValueError, OSError, chess.engine.EngineError) as exc:
            yield event({"error": str(exc)})
        yield event({"end": True})

    return stream(feed())


@router.post("/jobs")
async def start(body: Batch, request: Request):
    if request.app.state.scheduler.benchmark_config is not None:
        raise ValueError("Дождитесь завершения бенчмарка")
    config = settings()
    if body.mode and body.resume_id is None:
        if set(body.diagnostic_filter) - {"target_piece","target_phase"} or (
            body.diagnostic_filter.get("target_piece") not in (None,"B","N","R","Q","P","K") or
            body.diagnostic_filter.get("target_phase") not in (None,"Дебют","Миттельшпиль","Эндшпиль")):
            raise ValueError("Некорректный диагностический фильтр")
        if body.mode == "diagnostic" and not any(body.diagnostic_filter.values()):
            raise ValueError("Выберите фигуру или стадию партии")
        config = config.model_copy(update={"analysis_mode":body.mode,"diagnostic_filter":body.diagnostic_filter})
    return request.app.state.batch.start(body.ids, config, body.only_unreviewed, body.resume_id)


@router.get("/jobs/latest")
async def latest(request: Request):
    return request.app.state.batch.state()


@router.post("/jobs/{job_id}/stop")
async def stop(job_id: int, request: Request):
    batch = request.app.state.batch
    if batch.job != job_id or not batch.task or batch.task.done():
        raise ValueError("Этот пакет не выполняется")
    await batch.close()
    return batch.state(job_id)


@router.get("/jobs/{job_id}/events")
async def progress(job_id: int, request: Request):
    batch = request.app.state.batch
    if not batch.state(job_id):
        raise KeyError("Пакет не найден")

    async def feed():
        while True:
            value = batch.state(job_id)
            yield event(value)
            if value["status"] != "running":
                break
            await asyncio.sleep(0.4)

    return stream(feed())


@router.get("/tension")
def tension(fen: str):
    board = chess.Board(valid_fen(fen))
    result = []
    for square in chess.SQUARES:
        piece = board.piece_at(square)
        white, black = (
            [chess.square_name(s) for s in board.attackers(color, square)] for color in chess.COLORS
        )
        if (white and black) or (piece and (black if piece.color else white)):
            result.append(
                dict(
                    square=chess.square_name(square),
                    defender=("white" if piece.color else "black") if piece else None,
                    white=len(white),
                    black=len(black),
                    white_attackers=white,
                    black_attackers=black,
                )
            )
    return result


@router.get("/scheduler/status")
async def scheduler_status(request: Request):
    scheduler = request.app.state.scheduler
    if scheduler.key is None or (not scheduler.pending and
            not any(s.task for s in scheduler.slots) and
            not (scheduler.live_slot and scheduler.live_slot.task)):
        await scheduler.configure(settings())
    return scheduler.status()


@router.get("/cache/stats")
def stats():
    return cache_stats()


@router.post("/cache/compact")
def compact():
    return compact_cache()


@router.post("/refinement/enqueue")
async def enqueue(body: refinement.RefinementRequest, request: Request):
    result = refinement.enqueue(body)
    request.app.state.refinement.wake.set()
    return result


@router.get("/refinement/status")
def refinement_status(game_id: int | None = None, ply: int | None = None):
    return refinement.status(game_id,ply)


@router.get("/benchmarks")
def benchmarks():
    return benchmark.history()


@router.post("/benchmarks/run")
async def run_benchmark(body: benchmark.BenchmarkRequest, request: Request):
    scheduler = request.app.state.scheduler
    batch = request.app.state.batch
    if batch.task and not batch.task.done():
        raise ValueError("Остановите пакет перед бенчмарком")
    async def feed():
        updates = asyncio.Queue()
        async def produce():
            try:
                result = await benchmark.run(scheduler,settings(),body,updates.put_nowait)
                updates.put_nowait({"result":result})
            except Exception as exc:
                updates.put_nowait({"error":str(exc)})
            finally:
                updates.put_nowait(None)
        task = asyncio.create_task(produce())
        try:
            while (item := await updates.get()) is not None:
                yield event(item)
        finally:
            task.cancel()
            await asyncio.gather(task,return_exceptions=True)
    return stream(feed())
