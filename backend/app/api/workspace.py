import asyncio
import io
import json
from tempfile import SpooledTemporaryFile
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import PlainTextResponse

from app.config import Settings, save_settings, settings
from app.db.database import rows
from app.schemas.models import (
    Attempt,
    Chapter,
    CoachPrescription,
    EditedChapter,
    WoodSet,
)
from app.services import ai_bridge, analytics, puzzles, repertoire

router = APIRouter()


@router.get("/settings")
def get_settings() -> Settings:
    cfg = settings()
    return cfg.model_copy(update={"llm_api_key": "••••••••" if cfg.llm_api_key else ""})


@router.put("/settings")
def update_settings(body: Settings) -> Settings:
    if body.llm_api_key == "••••••••":
        previous = settings()
        body = body.model_copy(update={"llm_api_key": previous.llm_api_key if body.llm_base_url == previous.llm_base_url else ""})
    save_settings(body)
    return get_settings()


def filters(
    category: str = "",
    side: Literal["white", "black", ""] = "",
    rated_only: bool = True,
    min_moves: int = Query(8, ge=0),
    last_n: int | None = Query(None, ge=1),
    days: int = 0,
):
    if days not in (0, 7, 30, 90):
        raise ValueError("Период: 7, 30, 90 дней или всё время")
    return dict(
        category=category,
        side=side,
        rated_only=rated_only,
        min_moves=min_moves,
        last_n=last_n,
        days=days,
    )


@router.get("/analytics")
def stats(selection: dict = Depends(filters)):
    return analytics.report(settings().username, **selection)


@router.get("/studies")
def studies(kind: str = "study"):
    return rows(
        "SELECT id,title,side,book,updated FROM studies WHERE kind=? ORDER BY updated DESC,id DESC",
        (kind,),
    )


@router.get("/studies/{chapter_id}")
def chapter(chapter_id: int):
    return repertoire.chapter(chapter_id)


@router.post("/studies/book")
def import_book(body: Chapter):
    return repertoire.import_book(body)


@router.post("/studies/export", response_class=PlainTextResponse)
def export_chapter(body: EditedChapter):
    return repertoire.edited_pgn(body)


@router.post("/studies")
def create(body: EditedChapter):
    return repertoire.save_chapter(body)


@router.put("/studies/{chapter_id}")
def update(chapter_id: int, body: EditedChapter):
    return repertoire.save_chapter(body, chapter_id)


@router.get("/repertoire/deviations")
def radar():
    return repertoire.deviations(settings().username)


@router.post("/puzzles/import")
async def load_csv(request: Request):
    with SpooledTemporaryFile(max_size=2**20) as spool:
        async for chunk in request.stream():
            spool.write(chunk)
        spool.seek(0)
        with io.TextIOWrapper(spool, encoding="utf-8-sig", newline="") as text:
            return await asyncio.to_thread(puzzles.import_csv, text)


@router.post("/puzzles/personal")
def personal(theme: str = "", selection: dict = Depends(filters)):
    return puzzles.from_errors(settings().username, theme, selection if theme else None)


@router.get("/puzzles/next")
def puzzle(
    source: str = "",
    theme: str = "",
    min_rating: int | None = None,
    max_rating: int | None = None,
    ignore_quarantine: bool = False,
    set_id: int | None = None,
):
    return puzzles.next_puzzle(source, theme, min_rating, max_rating, ignore_quarantine, set_id)


@router.get("/puzzles/sets")
def sets():
    return rows(
        "SELECT id,name,round,cursor,round_seconds,last_seconds,json_array_length(puzzle_ids) AS size FROM woodpecker_sets ORDER BY id DESC"
    )


@router.get("/puzzles/sets/{set_id}/rounds")
def rounds(set_id: int):
    return rows(
        "SELECT round,seconds,finished FROM woodpecker_rounds WHERE set_id=? ORDER BY round DESC",
        (set_id,),
    )


@router.post("/puzzles/sets")
def create_set(body: WoodSet):
    return puzzles.create_set(body)


@router.post("/puzzles/{puzzle_id}/attempt")
def attempt(puzzle_id: int, body: Attempt):
    return puzzles.attempt(puzzle_id, body.moves, body.ignore_quarantine, body.set_id, body.round)


@router.get("/coach/dossier", response_class=PlainTextResponse)
def dossier(selection: dict = Depends(filters)):
    return ai_bridge.dossier(settings().username, **selection)


@router.get("/coach/dossier/game/{game_id}", response_class=PlainTextResponse)
def game_dossier(game_id: int):
    return ai_bridge.game_dossier(game_id)


@router.get("/coach/focus")
def focus():
    return ai_bridge.active_focus()


@router.post("/coach/preview")
def preview(body: CoachPrescription):
    return body


@router.get("/repertoire/position")
def position(fen: str, side: Literal["white", "black"]):
    return repertoire.position_stats(fen, settings().username, side)


@router.post("/coach/plans")
def prescribe(body: CoachPrescription):
    return ai_bridge.save_plan(body)


@router.get("/coach/plans")
def plans():
    return [
        {"id": r["id"], "created": r["created"], **json.loads(r["content"])}
        for r in rows("SELECT * FROM prescriptions ORDER BY id DESC")
    ]
