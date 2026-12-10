import asyncio
import json

import chess
import chess.engine
from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse

from app.config import settings
from app.engine.jobs import job_state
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
async def live(request: Request, fen: str, depth: int = Query(16, ge=1, le=32)):
    board = chess.Board(valid_fen(fen))

    async def feed():
        try:
            async for update in request.app.state.live.stream(board, settings(), depth):
                yield event(update)
        except (ValueError, OSError, chess.engine.EngineError) as exc:
            yield event({"error": str(exc)})
        yield event({"end": True})

    return stream(feed())


@router.post("/jobs")
async def start(body: Batch, request: Request):
    return request.app.state.batch.start(body.ids, settings())


@router.get("/jobs/latest")
def latest():
    return job_state()


@router.get("/jobs/{job_id}/events")
async def progress(job_id: int):
    if not job_state(job_id):
        raise KeyError("Пакет не найден")

    async def feed():
        while True:
            value = job_state(job_id)
            yield event(value)
            if value["status"] != "running":
                break
            await asyncio.sleep(0.4)

    return stream(feed())
