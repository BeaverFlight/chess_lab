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
async def live(
    request: Request,
    fen: str = chess.STARTING_FEN,
    start_fen: str | None = None,
    moves: list[str] = Query(default=[]),
    show_threat: bool = False,
    depth: int = Query(16, ge=1, le=32),
):
    board = chess.Board(valid_fen(start_fen or (chess.STARTING_FEN if moves and any(moves) else fen)))
    for uci in " ".join(moves).split():
        move = chess.Move.from_uci(uci)
        if move not in board.legal_moves:
            raise ValueError("Нелегальный ход в истории позиции")
        board.push(move)

    async def feed():
        try:
            async for update in request.app.state.live.stream(board, settings(), depth, show_threat):
                yield event(update)
        except (ValueError, OSError, chess.engine.EngineError) as exc:
            yield event({"error": str(exc)})
        yield event({"end": True})

    return stream(feed())


@router.post("/jobs")
async def start(body: Batch, request: Request):
    return request.app.state.batch.start(body.ids, settings(), body.only_unreviewed, body.resume_id)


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
