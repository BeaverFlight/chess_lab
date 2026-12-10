import asyncio
import json
import threading

from fastapi import APIRouter, Query
from fastapi.responses import StreamingResponse

from app.db.database import library_db
from app.schemas.training import DownloadRequest
from app.services import lichess_loader

router = APIRouter(prefix="/library")
TASKS = set()


@router.get("/status")
def status():
    tables = (
        "lib_puzzles",
        "endgame_lessons",
        "exchange_drills",
        "blunder_drills",
        "prophylaxis_drills",
        "master_games",
        "sparring_tabiyas",
    )
    with library_db() as conn:
        counts = {
            table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in tables
        }
        sources = {
            row["source"]: row["count"]
            for row in conn.execute("SELECT source,COUNT(*) AS count FROM lib_puzzles GROUP BY source")
        }
    return {"counts": counts, "puzzle_sources": sources, "download": lichess_loader.job()}


@router.post("/lichess/download")
async def download(body: DownloadRequest):
    if body.min_rating > body.max_rating:
        raise ValueError("Минимальный рейтинг выше максимального")
    params = body.model_dump()
    job_id = lichess_loader.create_job(params)
    event = threading.Event()
    lichess_loader.ACTIVE[job_id] = event

    async def worker():
        try:
            await asyncio.to_thread(lichess_loader.run_download, job_id, params, event)
        except Exception:
            # The durable job row contains the error for SSE and the status panel.
            pass

    task = asyncio.create_task(worker())
    TASKS.add(task)
    task.add_done_callback(TASKS.discard)
    return {"id": job_id, "status": "pending"}


@router.get("/lichess/progress")
async def progress(job_id: str | None = None):
    async def events():
        while True:
            current = lichess_loader.job(job_id)
            yield "event: progress\ndata: " + json.dumps(current, ensure_ascii=False) + "\n\n"
            if not current or current["status"] in ("complete", "cancelled", "failed"):
                return
            await asyncio.sleep(0.5)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/lichess/cancel")
def cancel(job_id: str = Query(...)):
    return lichess_loader.cancel(job_id)
