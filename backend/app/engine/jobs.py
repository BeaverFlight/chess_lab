import asyncio
import json

from app.db.database import db, one, rows
from app.engine.evaluator import review
from app.engine.uci_manager import UciEngine


class BatchQueue:
    def __init__(self):
        self.task = None

    def start(self, ids, config):
        if self.task and not self.task.done():
            raise ValueError("Пакетный анализ уже выполняется")
        available = {r["id"] for r in rows("SELECT id FROM games")}
        selected = list(dict.fromkeys(ids)) if ids else sorted(available)
        if not selected or not set(selected) <= available:
            raise ValueError("Выберите импортированные партии")
        with db() as conn:
            job = conn.execute(
                "INSERT INTO jobs(status,total) VALUES('running',?)", (len(selected),)
            ).lastrowid
        self.task = asyncio.create_task(self.run(job, selected, config))
        return {"id": job}

    async def run(self, job, ids, config):
        queue = iter(ids)
        errors = []

        async def worker():
            async with UciEngine.open(config.engine_path) as engine:
                for game_id in queue:
                    try:
                        await review(game_id, engine, config)
                    except Exception as exc:
                        errors.append(f"Партия №{game_id}: {exc}")
                    with db() as conn:
                        conn.execute(
                            "UPDATE jobs SET done=done+1,errors=? WHERE id=?", (json.dumps(errors), job)
                        )

        try:
            results = await asyncio.gather(
                *(worker() for _ in range(min(config.workers, len(ids)))), return_exceptions=True
            )
            errors.extend(str(e) for e in results if isinstance(e, BaseException))
            status = "failed" if errors else "complete"
        except asyncio.CancelledError:
            status = "interrupted"
        finally:
            with db() as conn:
                conn.execute(
                    "UPDATE jobs SET status=?,errors=? WHERE id=?", (status, json.dumps(errors), job)
                )

    async def close(self):
        if self.task and not self.task.done():
            self.task.cancel()
            await self.task


def job_state(job=None):
    row = (
        one("SELECT * FROM jobs WHERE id=?", (job,))
        if job
        else one("SELECT * FROM jobs ORDER BY id DESC LIMIT 1")
    )
    if row:
        row["errors"] = json.loads(row["errors"])
    return row
