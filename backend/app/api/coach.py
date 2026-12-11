from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse

from app.api.workspace import filters
from app.config import settings
from app.db.database import rows
from app.schemas.patch import ApplyInput, PatchInput
from app.services import ai_context as ctx
from app.services import ai_patcher

router = APIRouter(prefix="/coach")


@router.get("/context/game/{game_id}", response_class=PlainTextResponse)
async def game(
    game_id: int, mode: Literal["full", "blunders"] = "full", preset: str = "game"
):
    return await ctx.game_context(game_id, mode) + ctx.contract(preset)


@router.get("/context/position", response_class=PlainTextResponse)
async def position(
    fen: str, game_id: int | None = None, ply: int | None = None, preset: str = "game"
):
    return await ctx.position_context(fen, game_id, ply) + ctx.contract(preset)


@router.get("/context/analytics", response_class=PlainTextResponse)
def analytics(
    selection: Annotated[dict, Depends(filters)],
    theme: str = "",
    preset: str = "training",
):
    return ctx.analytics_context(selection, theme) + ctx.contract(preset)


@router.get("/context/study/{chapter_id}", response_class=PlainTextResponse)
async def study(chapter_id: int, fen: str = "", preset: str = "repertoire"):
    return await ctx.study_context(chapter_id, fen) + ctx.contract(preset)


@router.get("/context/puzzle/{puzzle_id}", response_class=PlainTextResponse)
async def puzzle(puzzle_id: str, played: str = "", preset: str = "training"):
    return await ctx.puzzle_context(puzzle_id, played) + ctx.contract(preset)


@router.post("/patch/preview")
def preview(body: PatchInput):
    return ai_patcher.process(body.text)


@router.post("/patch/apply")
def apply(body: ApplyInput):
    return ai_patcher.process(body.text, body.selected)


@router.get("/patches")
def history():
    return rows("SELECT id,title,created,undone FROM coach_patches ORDER BY id DESC")


@router.post("/patch/{patch_id}/undo")
def undo(patch_id: int):
    return ai_patcher.undo(patch_id)


@router.post("/direct")
async def direct(body: PatchInput):
    cfg = settings()
    if not cfg.llm_model or not cfg.llm_base_url.startswith(("https://", "http://")):
        raise ValueError("Укажите адрес API и модель в настройках")
    headers = {"Authorization": "Bearer " + cfg.llm_api_key} if cfg.llm_api_key else {}
    async with httpx.AsyncClient(timeout=120) as client:
        try:
            res = await client.post(
                cfg.llm_base_url.rstrip("/") + "/chat/completions",
                headers=headers,
                json={
                    "model": cfg.llm_model,
                    "messages": [{"role": "user", "content": body.text}],
                },
            )
            res.raise_for_status()
            answer = res.json()["choices"][0]["message"]["content"]
            if not isinstance(answer, str) or not answer.strip():
                raise ValueError()
        except (httpx.HTTPError, ValueError, IndexError, KeyError, TypeError) as exc:
            raise ValueError(
                "Сервис модели не вернул ответ. Проверьте адрес, модель и ключ."
            ) from exc
    return {"text": answer}


@router.get("/context/master/{lesson_id}", response_class=PlainTextResponse)
def master_context(lesson_id: int, preset: str = "lesson"):
    from app.services.master_games import lesson
    import json

    game, stops, row = lesson(lesson_id)
    return row["title"] + "\n\n" + str(game) + "\n\n" + json.dumps(stops,ensure_ascii=False) + ctx.contract(preset)


@router.get("/context/preparation", response_class=PlainTextResponse)
def preparation_context(
    selection: Annotated[dict, Depends(filters)],
    window: Literal["5", "10", "20"] = "10",
    preset: str = "training",
):
    from app.services import preparation

    report = preparation.report(settings().username, int(window), **selection)
    return (
        "# Подготовка по сыгранным партиям\nОкна по "
        + window
        + " последовательных разобранных партий каждого контроля.\n"
        + ctx.compact(selection)
        + "\n"
        + ctx.compact(report)
        + ctx.contract(preset)
    )


@router.get("/context/cognitive", response_class=PlainTextResponse)
def cognitive_context(preset: str = "training"):
    return ctx.cognitive_context() + ctx.contract(preset)
