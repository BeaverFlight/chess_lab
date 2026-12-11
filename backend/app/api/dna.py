from typing import Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from app.config import settings
from app.db.database import db
from app.engine import refinement
from app.services import style_analysis

router=APIRouter()


@router.post("/dna/recompute")
def recompute():
    return style_analysis.recompute()


@router.get("/dna/profile")
def profile(window: Literal["month","25"]="month",category: str="",side: Literal["","white","black"]="",
            rated_only: bool=True,last_n: int | None=Query(None,ge=1,le=100000)):
    return style_analysis.profile(window=window,category=category,side=side,rated_only=rated_only,last_n=last_n)


@router.get("/practical/profile")
def practical(category: str="",side: Literal["","white","black"]="",rated_only: bool=True,
              last_n: int | None=Query(None,ge=1,le=100000)):
    return style_analysis.practical_profile(category=category,side=side,rated_only=rated_only,last_n=last_n)


class RefineBody(BaseModel):
    limit: int=Field(25,ge=1,le=100)
    depth: int | None=Field(None,ge=2,le=32)


def select_refinements(body):
    cfg=settings()
    if not cfg.username:
        raise ValueError("Укажите игровой ник")
    depth=body.depth or cfg.deep_depth
    with db() as conn:
        candidates=conn.execute("""SELECT m.game_id,m.ply FROM moves m JOIN reviews r USING(game_id,ply)
            JOIN games g ON g.id=m.game_id
            WHERE (g.white=? COLLATE NOCASE OR g.black=? COLLATE NOCASE)
            AND m.phase='Миттельшпиль' AND r.mate_before IS NULL AND abs(r.cp_before)<=400
            AND (r.critical_gap_cp>=120 OR r.loss>=10 OR coalesce(json_extract(r.stability_json,'$.score_volatility'),0)>=40)
            AND json_array_length(r.top_lines)<5
            AND NOT EXISTS (SELECT 1 FROM refinement_queue q WHERE q.game_id=m.game_id AND q.ply=m.ply
                AND q.target_multipv>=5 AND q.target_depth>=? AND q.status IN ('pending','running','done'))
            ORDER BY coalesce(r.critical_gap_cp,0) DESC,r.loss DESC LIMIT ?""",
            (cfg.username,cfg.username,depth,body.limit)).fetchall()
    return [refinement.enqueue(refinement.RefinementRequest(game_id=g,ply=p,target_depth=depth,target_multipv=5,
              reason="Практическая сложность",priority=5))["id"] for g,p in candidates]


@router.post("/practical/refine")
async def refine(body: RefineBody,request: Request):
    ids=await run_in_threadpool(select_refinements,body)
    request.app.state.refinement.wake.set()
    return dict(ids=ids,queued=len(ids))


class MaiaPaths(BaseModel):
    maia_engine_path: str=""
    maia_weights_path: str=""


@router.post("/maia/check")
async def maia_check(body: MaiaPaths):
    import chess
    from app.engine.maia_adapter import MaiaAdapter
    cfg=settings().model_copy(update=body.model_dump())
    return await MaiaAdapter(cfg).predict_human_moves(chess.Board())


class MaiaPrediction(BaseModel):
    fen: str
    top_k: int=Field(5,ge=1,le=100)


@router.post("/maia/predict")
async def maia_predict(body: MaiaPrediction):
    import chess
    from app.schemas.models import valid_fen
    from app.engine.maia_adapter import MaiaAdapter
    return await MaiaAdapter(settings()).predict_human_moves(chess.Board(valid_fen(body.fen)),body.top_k)


class MasterStyleRequest(BaseModel):
    names: list[str]=Field(default_factory=list,max_length=100)
    depth: int=Field(16,ge=2,le=32)
    multipv: int=Field(3,ge=2,le=5)


@router.get("/dna/masters")
def master_status(request: Request):
    return request.app.state.master_styles.status()


@router.post("/dna/masters/start")
async def master_start(body: MasterStyleRequest,request: Request):
    return request.app.state.master_styles.start(body.names,body.depth,body.multipv)


@router.post("/dna/masters/cancel")
async def master_cancel(request: Request):
    return await request.app.state.master_styles.cancel()
