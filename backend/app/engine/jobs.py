import asyncio
import json

from app.db.database import db, one, rows
from app.engine.evaluator import review
from app.engine.uci_manager import UciEngine


class BatchQueue:
    def __init__(self):
        self.task = None

    def start(self, ids, config, only_unreviewed=True, resume_id=None):
        if self.task and not self.task.done():
            raise ValueError("Пакетный анализ уже выполняется")
        available = {r["id"]: r["reviewed"] for r in rows("SELECT id,reviewed FROM games")}
        if resume_id:
            previous = job_state(resume_id)
            if (
                not previous
                or previous["status"] not in ("interrupted", "failed")
                or not previous["selected_ids"]
            ):
                raise ValueError("Этот пакет нельзя возобновить")
            ids = [i for i in previous["selected_ids"] if i not in previous["completed_ids"]]
            if not ids:
                raise ValueError("Пакет уже обработан")
            only_unreviewed = False
        selected = list(dict.fromkeys(ids)) if ids else sorted(available)
        if not selected or not set(selected) <= available.keys():
            raise ValueError("Выберите импортированные партии")
        if only_unreviewed:
            selected = [i for i in selected if not available[i]]
        if not selected:
            raise ValueError("Все выбранные партии уже разобраны")
        with db() as conn:
            job = conn.execute(
                "INSERT INTO jobs(status,total,selected_ids) VALUES('running',?,?)",
                (len(selected), json.dumps(selected)),
            ).lastrowid
        self.task = asyncio.create_task(self.run(job, selected, config))
        return {"id": job}

    async def run(self, job, ids, config):
        queue = iter(ids)
        errors = []
        completed = []

        async def worker():
            async with UciEngine.open(config.engine_path, config.threads, config.hash_mb) as engine:
                for game_id in queue:
                    try:
                        await review(game_id, engine, config)
                        completed.append(game_id)
                    except Exception as exc:
                        errors.append(f"Партия №{game_id}: {exc}")
                    with db() as conn:
                        conn.execute(
                            "UPDATE jobs SET done=done+1,errors=?,completed_ids=? WHERE id=?",
                            (json.dumps(errors), json.dumps(completed), job),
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
        for key in ("errors", "selected_ids", "completed_ids"):
            row[key] = json.loads(row[key])
    return row
