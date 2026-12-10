from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from app.services import master_games, sparring

router = APIRouter()


class Guess(BaseModel):
    ply: int
    move: str


@router.get("/master-games")
def catalog():
    return master_games.catalog()


@router.post("/master-games/{key}/start")
def start(key: int):
    return master_games.start(key)


@router.post("/master-games/runs/{run}/guess")
async def guess(run: str, body: Guess):
    return await master_games.guess(run, body.ply, body.move)


@router.post("/master-games/{key}/collect")
def collect(key: int, ply: int, target: Literal["puzzle", "repertoire"]):
    return {"id": master_games.collect(key, ply, target)}


@router.get("/training/tabiyas")
def tabiyas():
    return sparring.tabiyas()


@router.post("/training/tabiyas/{key}/prepare")
def prepare(key: int, elo: int = 1400):
    if elo not in (1000, 1200, 1400, 1600, 1800):
        raise ValueError("Выберите уровень бота от 1000 до 1800 с шагом 200")
    return {"id": sparring.prepare_tabiya(key, elo)}


@router.post("/sparring/runs/{run}/save")
def save(run: str):
    return {"id": sparring.save_game(run)}


@router.get("/training/daily-playlist")
def playlist():
    from app.services import daily

    return daily.playlist()


@router.get("/training/skills")
def skills():
    from app.services import daily

    return daily.skills()


@router.get("/training/daily-puzzle/{key}")
def daily_puzzle(key: int):
    from app.services.training import get_puzzle

    return get_puzzle(f"lib:{key}")


@router.get("/training/repertoire/{key}")
def repertoire_card(key: int):
    from app.db.database import required

    return required("SELECT fen,side FROM repertoire_cards WHERE id=?", (key,))


@router.post("/training/repertoire/{key}")
def repertoire_attempt(key: int, move: str):
    from app.services import daily

    return daily.repertoire_attempt(key, move)
