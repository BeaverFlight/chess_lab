from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.workspace import filters
from app.config import settings
from app.services import advanced_analytics, calculation, game_metrics, preparation

router = APIRouter(prefix="/analytics")


class RecomputeInput(BaseModel):
    backfill_multipv: bool = False


@router.get("/overview")
def overview(selection: dict = Depends(filters)):
    return advanced_analytics.overview(settings().username, **selection)


@router.get("/compare")
def compare(window_a: str = "90", window_b: str = "30", selection: dict = Depends(filters)):
    return advanced_analytics.compare(settings().username, window_a, window_b, **selection)


@router.get("/heatmaps")
def heatmaps(
    mode: Literal["blunders", "bishop", "knight"] = "blunders",
    side: Literal["white", "black"] = "white",
    selection: dict = Depends(filters),
):
    selection.pop("side", None)
    return advanced_analytics.heatmaps(settings().username, mode, side, **selection)


@router.get("/opening-explorer")
def opening_explorer(
    side: Literal["white", "black"] = "white",
    fen: str = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
    selection: dict = Depends(filters),
):
    selection.pop("side", None)
    return advanced_analytics.opening_explorer(settings().username, side, fen, **selection)


@router.get("/structures")
def structures(selection: dict = Depends(filters)):
    return advanced_analytics.structures(settings().username, **selection)


@router.get("/deep-patterns")
def deep_patterns(selection: dict = Depends(filters)):
    return advanced_analytics.deep_patterns(settings().username, **selection)


@router.post("/recompute")
async def recompute(body: RecomputeInput | None = None):
    return await game_metrics.recompute(
        settings().username, bool(body and body.backfill_multipv)
    )


@router.get("/preparation")
def preparation_report(
    window: Literal["5", "10", "20"] = "10", selection: dict = Depends(filters)
):
    return preparation.report(settings().username, int(window), **selection)


class CalculationEntry(BaseModel):
    candidate: str
    alternative: str | None = None
    reply: str | None = None
    estimate: Literal["better", "equal", "worse"]


@router.get("/journal/{game_id}/{ply}")
def journal_position(game_id: int, ply: int):
    return calculation.position(game_id, ply)


@router.post("/journal/{game_id}/{ply}")
def save_calculation(game_id: int, ply: int, body: CalculationEntry):
    return calculation.submit(game_id, ply, body.model_dump())
