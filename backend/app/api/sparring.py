from typing import Literal

from fastapi import APIRouter, Query

from app.db.database import rows
from app.schemas.models import SparMove
from app.services import sparring

router = APIRouter(prefix="/sparring")


@router.get("")
def positions():
    return rows("SELECT * FROM sparring_positions ORDER BY id DESC")


@router.post("/replay")
def replay(game_id: int, ply: int = Query(ge=0), side: Literal["white", "black"] = "white", elo: int = Query(1500, ge=1000, le=2000)):
    return sparring.replay(game_id, ply, side, elo)


@router.post("/{position_id}/start")
async def start(position_id: int, bot_kind: Literal["stockfish","maia"]="stockfish"):
    return await sparring.start(position_id,bot_kind)


@router.post("/{position_id}/move")
async def play(position_id: int, body: SparMove):
    return await sparring.play(position_id, body)
