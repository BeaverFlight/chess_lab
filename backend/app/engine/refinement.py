"""Persistent refinement jobs; results enrich cache without overwriting game grades."""
import asyncio
import json
import logging
import chess
from pydantic import BaseModel, Field

from app.config import settings
from app.db.database import db, rows, required
from app.engine.eval_cache import cached, position_parts, practical_identity, completed_depth
from app.engine.scheduler import engine_session, P3


class RefinementRequest(BaseModel):
    game_id: int
    ply: int = Field(ge=1)
    target_depth: int = Field(22,ge=2,le=32)
    target_multipv: int = Field(3,ge=1,le=5)
    reason: str = Field("Ручное уточнение",max_length=500)
    priority: int = Field(3,ge=0,le=100)


def enqueue(body):
    move = required("SELECT fen FROM moves WHERE game_id=? AND ply=?",(body.game_id,body.ply))
    with db() as conn:
        old = conn.execute("SELECT id FROM refinement_queue WHERE game_id=? AND ply=? AND target_depth=? "
            "AND target_multipv=? AND status IN ('pending','running')",
            (body.game_id,body.ply,body.target_depth,body.target_multipv)).fetchone()
        if old:
            return {"id":old[0]}
        id = conn.execute("INSERT INTO refinement_queue(game_id,ply,fen,target_depth,target_multipv,reason,priority)"
            "VALUES(?,?,?,?,?,?,?)",(body.game_id,body.ply,move["fen"],body.target_depth,
                                    body.target_multipv,body.reason,body.priority)).lastrowid
        return {"id":id}


def status(game_id=None,ply=None):
    clauses,params = [],[]
    for key,value in (("game_id",game_id),("ply",ply)):
        if value is not None:
            clauses.append(key+"=?")
            params.append(value)
    result = rows("SELECT * FROM refinement_queue"+(" WHERE "+" AND ".join(clauses) if clauses else "")+
                  " ORDER BY id DESC LIMIT 200",params)
    for item in result:
        item["result"] = json.loads(item["result_json"]) if item["result_json"] else None
        item.pop("result_json")
    return result


class RefinementQueue:
    def __init__(self,scheduler):
        self.scheduler = scheduler
        self.wake = asyncio.Event()
        self.task = asyncio.create_task(self.run())
        self.wake.set()

    async def run(self):
        while True:
            await self.wake.wait()
            self.wake.clear()
            while True:
                with db() as conn:
                    row = conn.execute("SELECT * FROM refinement_queue WHERE status='pending' ORDER BY priority,id LIMIT 1").fetchone()
                    if row is None:
                        break
                    item = dict(row)
                    conn.execute("UPDATE refinement_queue SET status='running',error=NULL WHERE id=?",(item["id"],))
                try:
                    game = required("SELECT start_fen FROM games WHERE id=?",(item["game_id"],))
                    board = chess.Board(game["start_fen"])
                    for move in rows("SELECT uci FROM moves WHERE game_id=? AND ply<? ORDER BY ply",
                                     (item["game_id"],item["ply"])):
                        board.push_uci(move["uci"])
                    cfg = settings()
                    async with engine_session(cfg,P3,scheduler=self.scheduler) as engine:
                        value = await cached(engine,board,item["target_depth"],item["target_multipv"],
                                             time_limit=cfg.position_time_limit,strict_depth=True)
                        actual = completed_depth(value,min(item["target_multipv"],board.legal_moves.count()))
                        if actual < item["target_depth"]:
                            raise ValueError("Целевая глубина не достигнута")
                        with db() as conn:
                            conn.execute("UPDATE eval_cache_v2 SET keep_for_convergence=1 WHERE engine_key=? "
                                "AND position_key=? AND depth=? AND multipv>=?",
                                (practical_identity(engine),position_parts(board)[0],actual,item["target_multipv"]))
                            conn.execute("UPDATE refinement_queue SET status='done',result_json=? WHERE id=?",
                                         (json.dumps(value),item["id"]))
                except asyncio.CancelledError:
                    with db() as conn:
                        conn.execute("UPDATE refinement_queue SET status='pending' WHERE id=?",(item["id"],))
                    raise
                except Exception as exc:
                    logging.exception("Refinement %s",item["id"])
                    with db() as conn:
                        conn.execute("UPDATE refinement_queue SET status='failed',error=? WHERE id=?",(str(exc),item["id"]))

    async def close(self):
        self.task.cancel()
        await asyncio.gather(self.task,return_exceptions=True)
