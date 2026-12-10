import json

from fastapi import APIRouter, Query

from app.db.database import required, rows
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
        """SELECT m.*,r.cp,r.mate,r.best,r.pv,r.loss,r.accuracy,r.label,r.motifs FROM moves m
        LEFT JOIN reviews r USING(game_id,ply) WHERE game_id=? ORDER BY ply""",
        (game_id,),
    )
    for m in moves:
        m["pv"] = json.loads(m["pv"] or "[]")
        m["motifs"] = json.loads(m["motifs"] or "[]")
    return {**result, "moves": moves, "tree": tree(read_chapter(result["pgn"]))}
