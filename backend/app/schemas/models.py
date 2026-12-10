from typing import Literal

import chess
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ImportPGN(Model):
    pgn: str = Field(min_length=1)


class Sync(Model):
    username: str
    months: int = Field(1, ge=1, le=120)


class Batch(Model):
    mode: Literal["fast","standard","adaptive","research","diagnostic"] | None = None
    diagnostic_filter: dict[str,str] = Field(default_factory=dict)
    only_unreviewed: bool = True
    resume_id: int | None = None
    ids: list[int] = Field(default_factory=list)


class Chapter(ImportPGN):
    book: str = Field("", max_length=180)
    title: str = Field(min_length=1, max_length=180)
    kind: Literal["study", "repertoire"] = "study"
    side: Literal["white", "black"] = "white"


class Attempt(Model):
    ignore_quarantine: bool = False
    set_id: int | None = None
    round: int | None = None
    moves: list[str] = Field(min_length=1)


def valid_fen(value):
    board = chess.Board(value)
    if not board.is_valid():
        raise ValueError("Некорректная позиция FEN")
    return board.fen()


class Assignment(Model):
    title: str = Field(min_length=1, max_length=160)
    instruction: str = Field(min_length=1, max_length=4000)
    fen: str | None = None

    @field_validator("fen")
    @classmethod
    def check_position(cls, value):
        return valid_fen(value) if value is not None else None


class WeeklyFocus(Model):
    title: str = Field(min_length=1, max_length=180)
    rules_before_move: list[str] = Field(default_factory=list, max_length=30)
    recommended_themes: list[str] = Field(default_factory=list, max_length=30)


class Drill(Model):
    fen: str
    solution_uci: list[str] = Field(min_length=1, max_length=100)
    themes: list[str] | str
    prompt: str
    explanation: str

    @model_validator(mode="after")
    def legal(self):
        board = chess.Board(valid_fen(self.fen))
        for uci in self.solution_uci:
            move = chess.Move.from_uci(uci)
            if move not in board.legal_moves:
                raise ValueError("Нелегальный ход в решении задачи")
            board.push(move)
        return self


class RepertoireUpdate(Model):
    side: Literal["white", "black"]
    title: str = Field(min_length=1, max_length=180)
    fen: str
    good_moves: list[str] = Field(min_length=1, max_length=100)
    bad_moves: list[str] = Field(default_factory=list, max_length=100)
    idea_text: str
    stop_rule: str

    @model_validator(mode="after")
    def legal(self):
        board = chess.Board(valid_fen(self.fen))
        if board.turn != (self.side == "white"):
            raise ValueError("Проверьте сторону хода в репертуаре")

        def parse(token):
            try:
                move = board.parse_uci(token)
            except ValueError:
                move = board.parse_san(token)
            if move not in board.legal_moves:
                raise ValueError("Нелегальный ход в репертуаре")
            return move.uci()

        self.good_moves = list(dict.fromkeys(parse(m) for m in self.good_moves))
        self.bad_moves = list(dict.fromkeys(parse(m) for m in self.bad_moves))
        if set(self.good_moves) & set(self.bad_moves):
            raise ValueError("Один ход указан в двух списках")
        return self


class SparTask(Model):
    title: str = Field(min_length=1, max_length=180)
    fen: str
    side: Literal["white", "black"]
    bot_elo: int = Field(1500, ge=1000, le=1800)
    goal: Literal["win", "draw", "mate"]
    hint: str = ""

    @field_validator("fen")
    @classmethod
    def playable(cls, fen):
        result = valid_fen(fen)
        if chess.Board(result).is_game_over():
            raise ValueError("Позиция уже завершена")
        return result


class CoachPrescription(Model):
    schema_version: Literal["coach_prescription_v1"]
    summary: str = Field(min_length=1, max_length=8000)
    tasks: list[Assignment] = Field(default_factory=list, max_length=50)
    weekly_focus: WeeklyFocus | None = None
    custom_drills: list[Drill] = Field(default_factory=list, max_length=100)
    repertoire_updates: list[RepertoireUpdate] = Field(default_factory=list, max_length=100)
    sparring_tasks: list[SparTask] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def actionable(self):
        if not any(
            (
                self.tasks,
                self.weekly_focus,
                self.custom_drills,
                self.repertoire_updates,
                self.sparring_tasks,
            )
        ):
            raise ValueError("План должен содержать хотя бы одно задание или фокус недели")
        return self


class Branch(Model):
    uci: str = ""
    comment: str = ""
    children: list["Branch"] = Field(default_factory=list)


class EditedChapter(Chapter):
    tree: Branch | None = None


PsychTag = Literal[
    "Туннельное зрение",
    "Цейтнот",
    "Автопилот",
    "Не посчитал защиты",
    "Нет плана",
    "Плохой размен",
    "Тильт",
]


class MoveNote(Model):
    user_comment: str = Field("", max_length=8000)
    psych_tags: list[PsychTag] = Field(default_factory=list)


class WoodSet(Model):
    name: str = Field(min_length=1, max_length=180)
    count: int = Field(20, ge=1, le=500)
    source: str = ""
    theme: str = ""
    min_rating: int | None = None
    max_rating: int | None = None
    ignore_quarantine: bool = False


class SparMove(Model):
    run_id: str
    ply: int = Field(ge=0)
    move: str
