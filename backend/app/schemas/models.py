from typing import Literal

import chess
from pydantic import BaseModel, ConfigDict, Field, field_validator


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ImportPGN(Model):
    pgn: str = Field(min_length=1)


class Sync(Model):
    username: str
    months: int = Field(1, ge=1, le=120)


class Batch(Model):
    only_unreviewed: bool = True
    resume_id: int | None = None
    ids: list[int] = Field(default_factory=list)


class Chapter(ImportPGN):
    book: str = Field("", max_length=180)
    title: str = Field(min_length=1, max_length=180)
    kind: Literal["study", "repertoire"] = "study"
    side: Literal["white", "black"] = "white"


class Attempt(Model):
    ignore_quarantine:bool=False
    set_id:int|None=None
    round:int|None=None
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


class CoachPrescription(Model):
    schema_version: Literal["coach_prescription_v1"]
    summary: str = Field(min_length=1, max_length=8000)
    tasks: list[Assignment] = Field(min_length=1, max_length=50)


class Branch(Model):
    uci: str = ""
    comment: str = ""
    children: list["Branch"] = Field(default_factory=list)


class EditedChapter(Chapter):
    tree: Branch | None = None

PsychTag = Literal["Туннельное зрение","Цейтнот","Автопилот","Не посчитал защиты","Нет плана","Плохой размен","Тильт"]

class MoveNote(Model):
    user_comment:str=Field("",max_length=8000)
    psych_tags:list[PsychTag]=Field(default_factory=list)

class WoodSet(Model):
    name:str=Field(min_length=1,max_length=180)
    count:int=Field(20,ge=1,le=500)
    source:str=""
    theme:str=""
    min_rating:int|None=None
    max_rating:int|None=None
    ignore_quarantine:bool=False

class SparMove(Model):
    run_id:str
    ply:int=Field(ge=0)
    move:str
