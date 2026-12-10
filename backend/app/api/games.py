import json

import chess
from fastapi import APIRouter, Query

from app.db.database import db, required, rows
from app.engine.scores import summary
from app.schemas.models import ImportPGN, MoveNote, Sync
from app.schemas.patch import PersonalLine
from app.services.ai_patcher import normalize
from app.services.chesscom_sync import sync
from app.services.pgn_importer import import_pgn
from app.services.repertoire import read_chapter, tree

router = APIRouter(prefix="/games")


@router.get("")
def games(
    q: str = "",
    category: str = "",
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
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
            "iterations_json",
        ):
            m[key] = json.loads(m[key] or "[]")
        m["stability_json"] = json.loads(m["stability_json"] or "{}")
    return {
        **result,
        "moves": moves,
        "annotations": [
            {**json.loads(r["content"]), "ply": r["ply"], "author": r["author"]}
            for r in rows(
                "SELECT content,ply,author FROM game_annotations WHERE game_id=? ORDER BY id",
                (game_id,),
            )
        ],
        "scores": {
            side: summary([m for m in moves if m["side"] == side])
            for side in ("white", "black")
        },
        "tree": tree(read_chapter(result["pgn"])),
    }


@router.patch("/{game_id}/moves/{ply}/note")
def note(game_id: int, ply: int, body: MoveNote):
    with db() as conn:
        if not conn.execute(
            "UPDATE moves SET user_comment=?,psych_tags=? WHERE game_id=? AND ply=?",
            (
                body.user_comment,
                json.dumps(list(dict.fromkeys(body.psych_tags))),
                game_id,
                ply,
            ),
        ).rowcount:
            raise KeyError("Ход не найден")
        conn.execute(
            """INSERT INTO game_annotations(game_id,ply,author,content) VALUES(?,?,'blind',?)
                        ON CONFLICT(game_id,ply) WHERE author='blind' DO UPDATE SET content=excluded.content""",
            (game_id, ply, body.model_dump_json()),
        )
    return body


@router.put("/{game_id}/annotation")
def personal_annotation(game_id: int, body: PersonalLine):
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT start_fen FROM games WHERE id=?", (game_id,)
        ).fetchone()
        if not row:
            raise KeyError("Партия не найдена")
        history = normalize(chess.Board(row[0]), body.history)
        payload = json.dumps(
            {**body.model_dump(), "history": history}, ensure_ascii=False
        )
        key = json.dumps(history, separators=(",", ":"))
        old = conn.execute(
            "SELECT id FROM game_annotations WHERE game_id=? AND author='user' AND json_extract(content,'$.history')=?",
            (game_id, key),
        ).fetchone()
        if old:
            conn.execute(
                "UPDATE game_annotations SET content=? WHERE id=?", (payload, old[0])
            )
        else:
            conn.execute(
                "INSERT INTO game_annotations(game_id,ply,author,content) VALUES(?,?,'user',?)",
                (game_id, len(history), payload),
            )
    return {"saved": True}
