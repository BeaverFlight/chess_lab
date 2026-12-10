import json

from fastapi import APIRouter, Query

from app.db.database import required, rows
from app.engine.scores import summary
from app.schemas.models import ImportPGN, Sync
from app.services.chesscom_sync import sync
from app.services.pgn_importer import import_pgn
from app.services.repertoire import read_chapter, tree

router = APIRouter(prefix="/games")


@router.get("")
def games(
    q: str = "", category: str = "", offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=500)
):
    pattern = f"%{q}%"
    return rows(
        """SELECT id,white,black,played,opening,eco,result,control,category,reviewed FROM games
        WHERE (white LIKE ? OR black LIKE ? OR opening LIKE ?) AND (?='' OR category=?)
        ORDER BY played DESC,id DESC LIMIT ? OFFSET ?""",
        (pattern, pattern, pattern, category, category, limit, offset),
    )


@router.post("/import")
def load(body: ImportPGN):
    return import_pgn(body.pgn)


@router.post("/sync")
async def synchronize(body: Sync):
    return await sync(body.username, body.months)


@router.get("/{game_id}")
def game(game_id: int):
    result = required("SELECT * FROM games WHERE id=?", (game_id,))
    moves = rows(
        """SELECT m.*,r.* FROM moves m
        LEFT JOIN reviews r USING(game_id,ply) WHERE game_id=? ORDER BY ply""",
        (game_id,),
    )
    for m in moves:
        if m["cp_before"] is None:
            m["strict_accuracy"] = m["cpl_loss"] = m["is_top1"] = None
        for key in (
            "pv",
            "motifs",
            "top_lines",
            "allowed_motifs",
            "missed_motifs",
            "refutation_pv",
            "psych_tags",
        ):
            m[key] = json.loads(m[key] or "[]")
    return {
        **result,
        "moves": moves,
        "scores": {
            side: summary([m for m in moves if m["side"] == side]) for side in ("white", "black")
        },
        "tree": tree(read_chapter(result["pgn"])),
    }


from app.db.database import db
from app.schemas.models import MoveNote


@router.patch("/{game_id}/moves/{ply}/note")
def note(game_id: int, ply: int, body: MoveNote):
    with db() as conn:
        if not conn.execute(
            "UPDATE moves SET user_comment=?,psych_tags=? WHERE game_id=? AND ply=?",
            (body.user_comment, json.dumps(list(dict.fromkeys(body.psych_tags))), game_id, ply),
        ).rowcount:
            raise KeyError("Ход не найден")
    return body
