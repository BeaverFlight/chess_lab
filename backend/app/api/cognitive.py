from typing import Literal
from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from app.services import cognitive_lab as lab

router=APIRouter(prefix="/cognitive")
Mode=Literal["candidates","calc_tree","intuition_vs_calc","eval_calibration"]
Source=Literal["auto","game","master","puzzle","custom"]
Evaluation=Literal["winning","better","equal","worse","losing"]

class Candidate(BaseModel):
    move: str=Field(min_length=4,max_length=5)
    idea: Literal["","атака","позиция","защита"]=""
    at_sec: float=Field(0,ge=0,le=86400)

class Branch(BaseModel):
    moves: list[str]=Field(min_length=1,max_length=4)
    evaluation: Evaluation

class Payload(BaseModel):
    candidates: list[Candidate]=Field(default_factory=list,max_length=4)
    branches: list[Branch]=Field(default_factory=list,max_length=8)
    final_move: str | None=Field(None,min_length=4,max_length=5)
    illegal_attempts: int=Field(0,ge=0,le=10000)
    evaluation: Evaluation | None=None
    factors: list[str]=Field(default_factory=list,max_length=2)

class Submission(BaseModel):
    token: str=Field(min_length=32,max_length=32)
    confidence_pct: int=Field(ge=0,le=100)
    payload: Payload

class Intuition(BaseModel):
    token: str=Field(min_length=32,max_length=32)
    confidence_pct: int=Field(ge=0,le=100)
    move: str=Field(min_length=4,max_length=5)

@router.get("/next")
async def next_position(mode: Mode, source: Source="auto", fen: str | None=Query(None,max_length=200)):
    return await lab.next_task(mode,source,fen)

@router.post("/intuition")
def intuition(body: Intuition):
    return lab.intuition(body.token,body.move,body.confidence_pct)

@router.post("/finish")
async def finish(body: Submission):
    return await lab.finish(body.token,body.payload.model_dump(exclude_none=True),body.confidence_pct)

@router.get("/analytics")
def analytics():
    return lab.analytics()
