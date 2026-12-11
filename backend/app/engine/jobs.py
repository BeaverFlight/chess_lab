import asyncio
import json
import logging
import os
import time

from app.db.database import db, one, rows
from app.engine.evaluator import review
from app.engine.profiles import analysis_budget
from app.engine.uci_manager import UciEngine
from app.engine.scheduler import engine_session, budget as scheduler_budget, P2

log = logging.getLogger("uvicorn.error")


def cpu_budget():
    return len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else (os.cpu_count() or 1)


def group_openings(ids):
    """Stable prefix ordering keeps similar move sequences adjacent in the queue."""
    selected = set(ids)
    prefixes = {game_id: [] for game_id in ids}
    starts = {r["id"]: r["start_fen"] for r in rows("SELECT id,start_fen FROM games")
              if r["id"] in selected}
    for row in rows("SELECT game_id,uci FROM moves WHERE ply<=16 ORDER BY game_id,ply"):
        if row["game_id"] in selected:
            prefixes[row["game_id"]].append(row["uci"])
    return sorted(ids, key=lambda i: (starts.get(i, ""), tuple(prefixes[i])))


class BatchQueue:
    def __init__(self, scheduler=None):
        self.scheduler = scheduler
        self.task = None
        self.job = None
        self.telemetry = None

    def state(self, job=None):
        value = job_state(job)
        if value and value["id"] == self.job and self.telemetry:
            # The event loop owns the live state. Persist only checkpoints.
            value["telemetry"] = json.loads(json.dumps(self.telemetry))
        t = value and value.get("telemetry")
        if t and value["status"] == "running":
            now = time.time()
            t["elapsed"] = round(now - t["started"], 1)
            for w in t["workers"]:
                if w.get("phase_started") is not None:
                    w["phase_elapsed"] = round(now - w["phase_started"], 1)
                if w.get("last_info") is not None:
                    w["info_age"] = round(now - w["last_info"], 1)
        return value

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
            snapshot = (previous.get("telemetry") or {}).get("settings",{})
            profile_fields = ("analysis_mode","diagnostic_filter","quick_depth","deep_depth",
                              "quick_multipv","deep_multipv","refine_all","fast_depth","fast_multipv",
                              "research_depth","research_multipv","adaptive_volatility_cp",
                              "adaptive_gap_cp","adaptive_recent_depths","position_time_limit",
                              "position_retry_limit","legacy_cache_enabled")
            restored = {k:snapshot[k] for k in profile_fields if k in snapshot}
            # Old telemetry recorded effective depths, including hard-coded modes.
            if restored.get("analysis_mode") == "fast":
                restored.setdefault("fast_depth",snapshot.get("quick_depth",config.fast_depth))
                restored.setdefault("fast_multipv",snapshot.get("quick_multipv",config.fast_multipv))
            if restored.get("analysis_mode") == "research":
                restored.setdefault("research_depth",snapshot.get("quick_depth",config.research_depth))
                restored.setdefault("research_multipv",snapshot.get("quick_multipv",config.research_multipv))
            config = config.model_copy(update=restored)
            ids = [i for i in previous["selected_ids"] if i not in previous["completed_ids"]]
            if not ids:
                raise ValueError("Пакет уже обработан")
            only_unreviewed = False
        selected = list(dict.fromkeys(ids)) if ids else sorted(available)
        if not selected or not set(selected) <= available.keys():
            raise ValueError("Выберите импортированные партии")
        requested = len(selected)
        if only_unreviewed:
            selected = [i for i in selected if not available[i]]
        if not selected:
            raise ValueError("Все выбранные партии уже разобраны")
        selected = group_openings(selected)
        budget = cpu_budget()
        threads = min(config.threads, budget)
        workers = min(config.workers, len(selected), max(1, budget // threads))
        if self.scheduler:
            workers, threads, budget = scheduler_budget(config)
            workers = min(workers,len(selected))
            if not workers:
                raise ValueError("Нет бюджета для пакетного анализа")
        quick,deep,p1,p2 = analysis_budget(config)
        selected_set = set(selected)
        self.telemetry = {
            "settings": {
                **config.model_dump(exclude={"username", "quarantine_days", "llm_api_key"}),
                "requested_threads": config.threads, "requested_workers": config.workers,
                "threads": threads, "workers": workers, "cpu_budget": budget,
                "quick_depth":quick,"deep_depth":deep,
                "quick_multipv":p1,"deep_multipv":p2,
            },
            "requested_games": requested, "skipped_games": requested - len(selected),
            "total_plies": sum(r["n"] for r in rows("SELECT game_id,count(*) AS n FROM moves GROUP BY game_id")
                               if r["game_id"] in selected_set),
            "saved_plies": 0, "truncated_searches": 0, "cache_hits": 0,
            "cache_sources": {"local": 0, "sqlite": 0, "legacy": 0, "partial_local": 0, "singleflight": 0},
            "partial_saved": 0, "retries": 0, "singleflight_waits": 0, "pv_hints": 0,
            "refinements": 0, "refinement_reasons": {},
            "started": time.time(), "elapsed": 0,
            "workers": [{"id": i + 1, "phase": "starting", "phase_started": time.time()}
                        for i in range(workers)],
        }
        with db() as conn:
            job = conn.execute(
                "INSERT INTO jobs(status,total,selected_ids,telemetry) VALUES('running',?,?,?)",
                (len(selected), json.dumps(selected), json.dumps(self.telemetry)),
            ).lastrowid
        self.job = job
        log.info("ChessLab batch %s: %s games; %s engines x %s UCI threads; hash %s MiB; depth %s/%s; MultiPV %s/%s; limit %ss",
                 job, len(selected), workers, threads, config.hash_mb, quick,
                 deep, p1, p2, config.position_time_limit)
        self.task = asyncio.create_task(self.run(job, selected, config, threads, workers))
        return {"id": job}

    async def run(self, job, ids, config, threads, workers):
        queue = iter(ids)
        errors = []
        completed = []
        attempted = 0

        def checkpoint(status="running"):
            self.telemetry["elapsed"] = round(time.time() - self.telemetry["started"], 1)
            with db() as conn:
                conn.execute(
                    "UPDATE jobs SET status=?,done=?,errors=?,completed_ids=?,telemetry=? WHERE id=?",
                    (status, attempted, json.dumps(errors), json.dumps(completed),
                     json.dumps(self.telemetry), job),
                )

        async def worker(index):
            nonlocal attempted
            w = self.telemetry["workers"][index]
            def progress(values):
                if "phase" in values:
                    w["phase_started"] = time.time()
                if "search" in values:
                    w.pop("last_info", None)
                    w.pop("info_age", None)
                if "search_update" in values:
                    info = values["search_update"]
                    w.setdefault("search", {}).update(info)
                    for flag, counter in (("partial_saved", "partial_saved"), ("retry", "retries"),
                                          ("singleflight_wait", "singleflight_waits"), ("pv_hint", "pv_hints")):
                        if info.get(flag):
                            self.telemetry[counter] += 1
                    w["last_info"] = time.time()
                    if values["search_update"].get("source") == "cache":
                        self.telemetry["cache_hits"] += 1
                        source = values["search_update"].get("cache_source")
                        if source in self.telemetry["cache_sources"]:
                            self.telemetry["cache_sources"][source] += 1
                else:
                    if values.get("truncated_search"):
                        w["truncated_searches"] = w.get("truncated_searches", 0) + 1
                        self.telemetry["truncated_searches"] += 1
                    if values.get("refinement_reason"):
                        reason = values["refinement_reason"]
                        counts = self.telemetry["refinement_reasons"]
                        counts[reason] = counts.get(reason,0)+1
                        self.telemetry["refinements"] += 1
                    w.update(values)
            try:
                async with engine_session(config,P2,affinity=(job,index),scheduler=self.scheduler) as engine:
                    w["engine"] = engine.runtime
                    log.info("ChessLab batch %s worker %s: %s", job, index + 1, engine.runtime)
                    for game_id in queue:
                        w.update(game_id=game_id, done_plies=0, total_plies=0,
                                 search={}, truncated_searches=0, truncated_search=False)
                        w.pop("ply", None)
                        w.pop("san", None)
                        w.pop("last_info", None)
                        progress({"phase": "prepare"})
                        try:
                            await review(game_id, engine, config, progress)
                            completed.append(game_id)
                            self.telemetry["saved_plies"] += w.get("total_plies", 0)
                            log.info("ChessLab batch %s: game %s complete (%s/%s)",
                                     job, game_id, len(completed), len(ids))
                        except asyncio.CancelledError:
                            raise
                        except Exception as exc:
                            errors.append(f"Партия №{game_id}: {exc}")
                            log.exception("ChessLab batch %s game %s failed", job, game_id)
                            if isinstance(exc, TimeoutError):
                                attempted += 1
                                checkpoint()
                                raise
                        attempted += 1
                        checkpoint()
                progress({"phase": "finished"})
            except asyncio.CancelledError:
                progress({"phase": "interrupted"})
                raise
            except Exception as exc:
                progress({"phase": "failed", "error": str(exc)})
                raise

        tasks = [asyncio.create_task(worker(i)) for i in range(workers)]
        status = "failed"
        try:
            results = await asyncio.gather(*tasks, return_exceptions=True)
            errors.extend(str(e) or type(e).__name__ for e in results if isinstance(e, BaseException))
            status = "failed" if errors or len(completed) != len(ids) else "complete"
        except asyncio.CancelledError:
            status = "interrupted"
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        finally:
            checkpoint(status)
            log.info("ChessLab batch %s: %s, %s/%s complete", job, status, len(completed), len(ids))

    async def close(self):
        if self.task and not self.task.done():
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                # Cancellation before the coroutine first runs.
                if self.job:
                    with db() as conn:
                        conn.execute("UPDATE jobs SET status='interrupted' WHERE id=? AND status='running'", (self.job,))


def job_state(job=None):
    row = (
        one("SELECT * FROM jobs WHERE id=?", (job,))
        if job
        else one("SELECT * FROM jobs ORDER BY id DESC LIMIT 1")
    )
    if row:
        for key in ("errors", "selected_ids", "completed_ids"):
            row[key] = json.loads(row[key])
        row["telemetry"] = json.loads(row["telemetry"]) if row.get("telemetry") else None
    return row
