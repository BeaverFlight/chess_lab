from typing import Annotated, Literal

from pydantic import Field, StringConstraints, TypeAdapter

from app.schemas.models import Model, SparTask

Text = Annotated[str, StringConstraints(min_length=1, max_length=12000)]
Square = Annotated[str, StringConstraints(pattern="^[a-h][1-8]$")]
Color = Literal["green", "red", "yellow", "blue"]
Arrow = tuple[Square, Square, Color]
Side = Literal["white", "black"]
Moves = Annotated[list[Text], Field(min_length=1, max_length=200)]


class Variation(Model):
    label: Text
    moves: Moves
    comment: str = ""


class Note(Model):
    ply: int = Field(ge=1)
    comment: str = ""
    badge: str = ""
    arrows: list[Arrow] = Field(default_factory=list)
    highlights: list[tuple[Square, Color]] = Field(default_factory=list)
    variations: list[Variation] = Field(default_factory=list)


class Annotate(Model):
    type: Literal["annotate_game"]
    game_id: int
    summary_md: str = ""
    takeaways: list[Text] = Field(default_factory=list)
    move_notes: list[Note] = Field(default_factory=list)


class Line(Model):
    moves: Moves
    quality: Literal["good", "bad"]
    comment: str = ""
    stop_rule: str = ""
    arrows: list[Arrow] = Field(default_factory=list)


class Repertoire(Model):
    target_study_id: int | None = None
    type: Literal["upsert_repertoire"]
    side: Side
    title: Text
    book: Text
    base_fen: Text
    lines: list[Line] = Field(min_length=1)


class Study(Model):
    target_study_id: int | None = None
    type: Literal["create_study"]
    title: Text
    book: Text
    side: Side = "white"
    pgn: Text


class Stop(Model):
    ply: int = Field(ge=0)
    question: Text
    accepted_moves: Moves
    hint: str = ""
    explanation: Text


class Lesson(Model):
    type: Literal["create_master_lesson"]
    title: Text
    collection: Text
    side: Side
    white: Text
    black: Text
    opening: str = ""
    pgn: Text
    stops: list[Stop] = Field(min_length=1)


class Puzzle(Model):
    fen: Text
    moves: Moves
    themes: list[Text]
    mode: Literal["standard", "exchange", "blunder_check", "calculation", "prophylaxis"] = "standard"
    prompt: Text
    explanation: Text
    source_game_id: int | None = None


class Puzzles(Model):
    type: Literal["create_puzzles"]
    items: list[Puzzle] = Field(min_length=1)


class ExchangeDrills(Puzzles):
    type: Literal["create_exchange_drills"]


class BlunderDrills(Puzzles):
    type: Literal["create_blunder_checks","create_blunder_drills"]


class ProphylaxisDrills(Puzzles):
    type: Literal["create_prophylaxis_drills"]


class EndgameItem(SparTask):
    description: Text
    category: Text
    tier: int = Field(1,ge=1,le=10)
    move_limit: int = Field(30,ge=1,le=150)
    ideal_plan_md: Text
    target_wins: int = Field(3,ge=1,le=100)


class EndgameLessons(Model):
    type: Literal["create_endgame_lessons"]
    items: list[EndgameItem] = Field(min_length=1)


class Spar(SparTask):
    goal: Literal["win", "win_cleanly", "draw", "mate"]


class Sparring(Model):
    type: Literal["create_sparring"]
    items: list[Spar] = Field(min_length=1)


class Quota(Model):
    puzzles: int = Field(0, ge=0)
    endgame: int = Field(0, ge=0)
    repertoire: int = Field(0, ge=0)
    master_game: int = Field(0, ge=0)
    personal: int = Field(0, ge=0)


class Plan(Model):
    type: Literal["set_weekly_plan"]
    focus_title: Text
    rules_before_move: list[Text]
    recommended_themes: list[Text]
    daily_quota: Quota


class Wood(Model):
    type: Literal["create_woodpecker_set"]
    title: Text
    themes: list[Text]
    min_rating: int = Field(ge=0)
    max_rating: int = Field(ge=0)
    size: int = Field(ge=1, le=100)


Action = Annotated[
    Annotate | Repertoire | Study | Lesson | Puzzles | ExchangeDrills | BlunderDrills | ProphylaxisDrills | Sparring | EndgameLessons | Plan | Wood,
    Field(discriminator="type"),
]
actions = TypeAdapter(Action)


class Envelope(Model):
    schema_version: Literal["chesslab_patch_v2"]
    title: Text
    summary_md: str = ""
    actions: list[object] = Field(min_length=1, max_length=100)


class PatchInput(Model):
    text: str = Field(min_length=1, max_length=1000000)


class ApplyInput(PatchInput):
    selected: list[int] = Field(min_length=1, max_length=100)


class Mark(Model):
    orig: Square
    dest: Square | None = None
    brush: Color


class PersonalLine(Model):
    history: list[Text] = Field(max_length=1000)
    comment: str = Field(max_length=12000)
    marks: list[Mark] = Field(default_factory=list, max_length=64)
