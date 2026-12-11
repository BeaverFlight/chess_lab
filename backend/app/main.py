from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api import openings, cognitive, skills, dna, atlas, practice, analytics, coach, engine, games, library, sparring, training, workspace
from app.config import ROOT
from app.db.database import migrate
from app.engine.jobs import BatchQueue
from app.engine.scheduler import EngineScheduler
from app.engine.refinement import RefinementQueue
from app.services.master_styles import MasterStyleJob


@asynccontextmanager
async def lifespan(app):
    migrate()
    app.state.scheduler = EngineScheduler()
    app.state.batch = BatchQueue(app.state.scheduler)
    app.state.live = app.state.scheduler
    app.state.refinement = RefinementQueue(app.state.scheduler)
    app.state.master_styles = MasterStyleJob(app.state.scheduler)
    try:
        yield
    finally:
        try:
            await app.state.master_styles.close()
            await app.state.refinement.close()
            await app.state.batch.close()
        finally:
            await app.state.scheduler.close()


app = FastAPI(title="ChessLab", lifespan=lifespan)
origins = [f"http://{host}:{port}" for host in ("localhost", "127.0.0.1") for port in (5173, 8765)]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_methods=["GET", "POST", "PUT", "PATCH"],
    allow_headers=["Content-Type"],
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])


@app.middleware("http")
async def local_origin(request: Request, call_next):
    origin = request.headers.get("origin")
    if origin and origin not in origins and origin != str(request.base_url).rstrip("/"):
        return JSONResponse({"detail": "Доступ только из локального интерфейса"}, 403)
    return await call_next(request)


@app.exception_handler(ValueError)
async def invalid(request, exc):
    return JSONResponse({"detail": str(exc)}, 400)


@app.exception_handler(RequestValidationError)
async def fields(request, exc):
    names = ", ".join(".".join(map(str, e["loc"][1:])) for e in exc.errors())
    return JSONResponse({"detail": f"Проверьте значения полей: {names}"}, 422)


@app.exception_handler(KeyError)
async def missing(request, exc):
    return JSONResponse({"detail": exc.args[0]}, 404)


@app.exception_handler(httpx.HTTPError)
async def remote(request, exc):
    return JSONResponse({"detail": f"Не удалось получить архив Chess.com: {exc}"}, 502)


for router in (openings.router, cognitive.router, skills.router, dna.router, atlas.router, practice.router, games.router, engine.router, analytics.router, workspace.router, sparring.router, coach.router, library.router, training.router):
    app.include_router(router, prefix="/api")

dist = ROOT / "frontend/dist"
if dist.is_dir():
    app.mount("/", StaticFiles(directory=dist, html=True), name="chesslab")
