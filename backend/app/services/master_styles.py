"""Resumable master analysis via the shared engine scheduler.

A completed game is checkpointed in the isolated library. Searches are cached
by the existing evaluator. Partial/timeout results never certify a game.
"""
import asyncio
import io
import json
from collections import defaultdict

import chess
import chess.pgn
from starlette.concurrency import run_in_threadpool

from app.config import settings
from app.db.database import library_db
from app.engine.eval_cache import cached, completed_depth, practical_identity
from app.engine.evaluator import grade
from app.engine.scheduler import engine_session, P3
from app.services.move_preferences import VERSION, analyze_choice
from app.services.style_analysis import aggregate, dump, fingerprint

NAMES={"tal":"Михаил Таль","capablanca":"Хосе Рауль Капабланка","rubinstein":"Акиба Рубинштейн",
       "morphy":"Пол Морфи","alekhine":"Александр Алехин","kasparov":"Гарри Каспаров","aronin":"Лев Аронин"}


def label(name):
    return next((v for k,v in NAMES.items() if k in name.casefold()),name)


def catalog():
    with library_db() as conn:
        games=[dict(r) for r in conn.execute("SELECT * FROM master_games ORDER BY id")]
        baselines={r["master_name"]:dict(r) for r in conn.execute("SELECT * FROM master_style_baselines")}
    by_name=defaultdict(list)
    for game in games:
        if game["side"] in ("white","black"):
            by_name[game[game["side"]]].append(game)
    return by_name,baselines


def available():
    by_name,baselines=catalog()
    result=[]
    for name,games in sorted(by_name.items()):
        baseline=baselines.get(name)
        current=False
        data={}
        if baseline:
            try:
                data=json.loads(baseline["dimensions_json"])
                current=data.get("version")==VERSION
            except (ValueError,TypeError):
                pass
        result.append(dict(name=name,label_ru=label(name),available_games=len(games),
                           analyzed_games=baseline["n_games"] if current else 0,
                           n_choice_points=baseline["n_choice_points"] if current else 0,
                           dimensions=data.get("dimensions",{}) if current else {},axis_n=data.get("axis_n",{}) if current else {},
                           description=baseline["description"] if current else None))
    return result


def checkpoint(game,key):
    with library_db() as conn:
        row=conn.execute("SELECT * FROM master_style_game_cache WHERE game_id=? AND analysis_key=?",(game["id"],key)).fetchone()
    return dict(row) if row else None


def persist(game,key,choices,checked,total):
    with library_db() as conn:
        conn.execute("""INSERT OR REPLACE INTO master_style_game_cache(game_id,analysis_key,choices_json,checked_positions,total_positions)
                     VALUES(?,?,?,?,?)""",(game["id"],key,dump(choices),checked,total))


def publish(name,records,depth,multipv):
    choices=[x for record in records for x in json.loads(record["choices_json"])]
    result=aggregate(choices)
    dimensions=dict(version=VERSION,dimensions=result["dimensions"],
                    axis_n={k:v["n"] for k,v in result["axis_stats"].items()},
                    axis_games={k:v["n_games"] for k,v in result["axis_stats"].items()})
    description=f"Библиотечная подборка, методика v{VERSION}; глубина {depth}, MultiPV={multipv}. Не репрезентативная выборка карьеры."
    with library_db() as conn:
        conn.execute("""INSERT INTO master_style_baselines(master_name,label_ru,n_games,n_choice_points,dimensions_json,description)
            VALUES(?,?,?,?,?,?) ON CONFLICT(master_name) DO UPDATE SET label_ru=excluded.label_ru,n_games=excluded.n_games,
            n_choice_points=excluded.n_choice_points,dimensions_json=excluded.dimensions_json,description=excluded.description,
            updated_at=CURRENT_TIMESTAMP""",(name,label(name),len(records),len(choices),dump(dimensions),description))


class MasterStyleJob:
    def __init__(self,scheduler=None):
        self.scheduler=scheduler
        self.task=None
        self.state=dict(status="idle",done_games=0,total_games=0,checked_positions=0,skipped_positions=0,choice_points=0)

    def status(self):
        return {**self.state,"masters":available()}

    def start(self,names,depth,multipv):
        if self.task and not self.task.done():
            raise ValueError("Расчёт эталонов уже выполняется")
        by_name,_=catalog()
        if not names:
            names=list(by_name)
        if any(name not in by_name for name in names):
            raise ValueError("Мастер отсутствует в библиотеке")
        if not names:
            raise ValueError("В библиотеке нет партий мастеров")
        names=list(dict.fromkeys(names))
        self.state=dict(status="running",done_games=0,total_games=sum(len(by_name[n]) for n in names),
                        checked_positions=0,skipped_positions=0,choice_points=0,depth=depth,multipv=multipv,
                        current_master=None,current_game=None,current_ply=0,total_plies=0,error=None)
        self.task=asyncio.create_task(self.run(by_name,names,depth,multipv))
        return self.status()

    async def cancel(self):
        if self.task and not self.task.done():
            self.task.cancel()
            await asyncio.gather(self.task,return_exceptions=True)
        if self.state["status"]=="running":
            self.state["status"]="cancelled"
        return self.status()

    async def close(self):
        await self.cancel()

    async def run(self,by_name,names,depth,multipv):
        cfg=settings()
        try:
            async with engine_session(cfg,P3,scheduler=self.scheduler,affinity="master-style") as engine:
                for name in names:
                    self.state["current_master"]=label(name)
                    records=[]
                    for game in by_name[name]:
                        self.state.update(current_game=game["title"],current_ply=0,total_plies=0)
                        key=fingerprint([VERSION,practical_identity(engine),depth,multipv,game["pgn"],game["side"]])
                        record=checkpoint(game,key)
                        if record is None:
                            record=await self.analyze_game(engine,cfg,game,key,depth,multipv)
                        else:
                            self.state["checked_positions"]+=record["checked_positions"]
                        if record is not None:
                            records.append(record)
                            self.state["choice_points"]+=len(json.loads(record["choices_json"]))
                            # Publish each fully completed game; previous compatible
                            # checkpoints are included even when resuming.
                            publish(name,records,depth,multipv)
                        self.state["done_games"]+=1
            self.state["status"]="completed_with_gaps" if self.state["skipped_positions"] else "completed"
        except asyncio.CancelledError:
            self.state["status"]="cancelled"
            raise
        except Exception as exc:
            self.state.update(status="failed",error=str(exc))

    async def analyze_game(self,engine,cfg,game,key,depth,multipv):
        pgn=chess.pgn.read_game(io.StringIO(game["pgn"]))
        if pgn is None or pgn.errors:
            self.state["skipped_positions"]+=1
            return None
        board=pgn.board()
        line=list(pgn.mainline_moves())
        self.state["total_plies"]=len(line)
        previous=None
        choices=[]
        checked=total=0
        for ply,move in enumerate(line,1):
            self.state["current_ply"]=ply
            if ply>=14 and board.turn==(game["side"]=="white") and board.legal_moves.count()>=2:
                total+=1
                before=await cached(engine,board,depth,multipv,time_limit=cfg.position_time_limit,strict_depth=True)
                if completed_depth(before,min(multipv,board.legal_moves.count()))>=depth:
                    if before.get("mate") is None and abs(before["cp"])<=400:
                        # No need to search the actual move when the root cannot be a choice point.
                        from app.services.move_preferences import is_choice_point
                        if is_choice_point(board,ply,before["cp"],before.get("mate"),before["top_lines"],move,previous):
                            after_board=board.copy()
                            after_board.push(move)
                            after=await cached(engine,after_board,depth,multipv,time_limit=cfg.position_time_limit,strict_depth=True)
                            if not after_board.is_game_over() and completed_depth(after,min(multipv,after_board.legal_moves.count()))<depth:
                                self.state["skipped_positions"]+=1
                                board.push(move)
                                previous=move
                                continue
                            quality=grade(before,after,board.turn,move.uci())["strict_accuracy"]
                            choice=await run_in_threadpool(analyze_choice,board,ply,move,before["cp"],before.get("mate"),
                                before["top_lines"],quality,after.get("pv",[]),before.get("stability",{}).get("score_volatility"),previous)
                            if choice:
                                choices.append(dict(game_id=game["id"],ply=ply,**choice))
                    checked+=1
                    self.state["checked_positions"]+=1
                else:
                    self.state["skipped_positions"]+=1
            board.push(move)
            previous=move
        # Incomplete game can be retried; completed engine searches remain cached.
        if checked!=total:
            return None
        persist(game,key,choices,checked,total)
        return checkpoint(game,key)
