from fastapi import APIRouter, Query

from app.schemas.models import SparMove
from app.schemas.training import (
    CalculationAttempt,
    EvaluationAttempt,
    ExchangeAttempt,
    MoveAttempt,
    ProphylaxisAttempt,
    TrainingAttempt,
    VisionScore,
    WoodpeckerRequest,
)
from app.services import endgames, personal_drills, training, vision

router = APIRouter(prefix="/training")


@router.post("/personal/generate")
def generate_personal_drills():
    return personal_drills.generate()


@router.get("/puzzles/next")
def next_puzzle(
    source: str = "",
    themes: list[str] = Query(default=[]),
    min_rating: int | None = None,
    max_rating: int | None = None,
    ignore_quarantine: bool = False,
    set_id: int | None = None,
):
    return training.next_puzzle(source, themes, min_rating, max_rating, ignore_quarantine, set_id)


@router.post("/puzzles/{ref}/attempt")
def puzzle_attempt(ref: str, body: TrainingAttempt):
    return training.attempt(ref, body.moves, body.ignore_quarantine, body.set_id, body.round)


@router.get("/woodpecker/sets")
def woodpecker_sets():
    return training.woodpecker_sets()


@router.post("/woodpecker/sets")
def create_woodpecker(body: WoodpeckerRequest):
    return training.create_woodpecker(body)


@router.get("/woodpecker/sets/{set_id}/runs")
def woodpecker_runs(set_id: int):
    return training.woodpecker_runs(set_id)


@router.get("/endgames")
def endgame_lessons():
    return endgames.lessons()


@router.post("/endgames/{lesson_id}/start")
async def start_endgame(lesson_id: int):
    return await endgames.start(lesson_id)


@router.post("/endgames/{lesson_id}/move")
async def play_endgame(lesson_id: int, body: SparMove):
    return await endgames.play(lesson_id, body.run_id, body.ply, body.move)


@router.get("/exchanges")
def exchanges(card_id: int | None = None):
    return training.exchange_list(card_id)


@router.post("/exchanges/{drill_id}/attempt")
def exchange_attempt(drill_id: int, body: ExchangeAttempt):
    return training.exchange_attempt(drill_id, body.exchange, body.move)


@router.post("/exchanges/{drill_id}/evaluate")
async def exchange_evaluate(drill_id: int):
    return await vision.exchange_evaluation(drill_id)


@router.get("/blunders")
def blunders(card_id: int | None = None):
    return training.blunder_list(card_id)


@router.post("/blunders/{drill_id}/attempt")
def blunder_attempt(drill_id: int, body: MoveAttempt):
    return training.blunder_attempt(drill_id, body.move)


@router.get("/prophylaxis")
def prophylaxis(card_id: int | None = None):
    return training.prophylaxis_list(card_id)


@router.post("/prophylaxis/{drill_id}/attempt")
def prophylaxis_attempt(drill_id: int, body: ProphylaxisAttempt):
    return training.prophylaxis_attempt(drill_id, body.step, body.move)


@router.get("/vision/calculation")
def calculation():
    return training.calculation_puzzle()


@router.post("/vision/calculation/{puzzle_id}/attempt")
def calculation_attempt(puzzle_id: int, body: CalculationAttempt):
    return training.calculation_attempt(puzzle_id, body.moves)


@router.get("/vision/evaluations")
def evaluations():
    return vision.evaluation_list()


@router.post("/vision/evaluations/{drill_id}/attempt")
async def evaluation_attempt(drill_id: int, body: EvaluationAttempt):
    return await vision.evaluation_attempt(drill_id, body.estimate, body.factors, body.plan)


@router.get("/vision/scores")
def vision_scores(mode: str = "coordinates"):
    return vision.scores(mode)


@router.post("/vision/scores")
def save_vision_score(body: VisionScore):
    return vision.save_score(body)
