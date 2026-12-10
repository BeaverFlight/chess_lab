from typing import Literal

from pydantic import Field

from app.schemas.models import Model


class DownloadRequest(Model):
    min_rating: int = Field(800, ge=0, le=4000)
    max_rating: int = Field(2000, ge=100, le=4000)
    limit: int = Field(60000, ge=1, le=500000)
    themes: list[str] = Field(default_factory=list, max_length=12)


class TrainingAttempt(Model):
    moves: list[str] = Field(min_length=1, max_length=100)
    set_id: int | None = None
    round: int | None = None
    ignore_quarantine: bool = False


class WoodpeckerRequest(Model):
    name: str = Field(min_length=1, max_length=180)
    size: int = Field(30, ge=30, le=100)
    themes: list[str] = Field(default_factory=list, max_length=12)
    min_rating: int = Field(900, ge=0)
    max_rating: int = Field(1750, ge=1)
    personal_percent: int = Field(0, ge=0, le=100)


class ExchangeAttempt(Model):
    exchange: bool
    move: str


class MoveAttempt(Model):
    move: str


class ProphylaxisAttempt(Model):
    step: Literal[1, 2]
    move: str


class CalculationAttempt(Model):
    moves: list[str] = Field(min_length=3, max_length=4)


class EvaluationAttempt(Model):
    estimate: Literal["white", "equal", "black"]
    factors: list[str] = Field(min_length=1, max_length=2)
    plan: str = Field(min_length=3, max_length=4000)


class VisionScore(Model):
    mode: Literal["coordinates", "calculation", "evaluation"] = "coordinates"
    score: int = Field(ge=0)
    accuracy: float = Field(ge=0, le=100)
    duration: float = Field(gt=0, le=3600)
