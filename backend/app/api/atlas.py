from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.api.workspace import filters
from app.config import settings
from app.services import piece_labs, position_atlas, textbook

router=APIRouter()


class SearchInput(BaseModel):
    fen: str | None = Field(default=None,max_length=200)
    mode: Literal["exact","structural","tags","similar"]="similar"
    phase: str=""
    pawn_structure: str=""
    material_bucket: str=""
    tags: list[str]=Field(default_factory=list,max_length=30)
    sources: list[str]=Field(default_factory=list,max_length=6)
    preset: Literal["balanced","structure_first","piece_activity","king_attack","tactical"]="balanced"
    limit: int=Field(default=24,ge=1,le=100)
    piece: Literal["","B","N","R","Q","P","K"]=""


@router.get("/atlas/catalog")
def catalog():
    return position_atlas.catalog()


@router.post("/atlas/reindex")
def reindex():
    return position_atlas.reindex()


@router.post("/atlas/reindex/start")
def start_reindex():
    return position_atlas.start_reindex()


@router.get("/atlas/reindex/status")
def reindex_status():
    return position_atlas.reindex_status()


@router.post("/atlas/search")
def search(body: SearchInput):
    return position_atlas.search(**body.model_dump())


@router.get("/atlas/related")
def related(fen: str,preset: str="balanced",sources: str="",game_id: int | None=None):
    return position_atlas.related(fen,preset,[s for s in sources.split(",") if s],game_id)


@router.get("/atlas/game/{game_id}/{ply}")
def move_context(game_id: int,ply: int):
    return position_atlas.move_context(game_id,ply)


@router.get("/analytics/piece-lab/{piece}")
def lab(piece: Literal["B","N","R","Q","P","K"], selection: dict=Depends(filters)):
    return piece_labs.report(piece,settings().username,**selection)


@router.post("/textbook/rebuild")
def rebuild():
    return textbook.rebuild()


@router.get("/textbook")
def chapters():
    return textbook.get()

@router.get("/atlas/puzzle/{ref}")
def exercise(ref: str):
    from app.services.training import get_puzzle
    if ref.partition(":")[0] not in ("lib","personal"):
        raise ValueError("Неизвестный источник задачи")
    item=get_puzzle(ref)
    for key in ("line","line_uci","refutation_pv","card","explanation","played_uci"):
        item.pop(key,None)
    return item
