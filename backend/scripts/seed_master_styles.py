"""Calculate real master baselines from the isolated library; run with server stopped.

From backend: python scripts/seed_master_styles.py --depth 16 --multipv 3
"""
import argparse
import asyncio
import io
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import chess
import chess.pgn

from app.config import settings
from app.db.database import migrate,library_db
from app.engine.uci_manager import UciEngine
from app.engine.eval_cache import cached
from app.engine.evaluator import grade
from app.services.move_preferences import analyze_choice,VERSION
from app.services.style_analysis import aggregate,dump

NAMES={"tal":"Михаил Таль","capablanca":"Хосе Рауль Капабланка","rubinstein":"Акиба Рубинштейн",
       "morphy":"Пол Морфи","alekhine":"Александр Алехин","aljechin":"Александр Алехин",
       "karpov":"Анатолий Карпов","petrosian":"Тигран Петросян","fischer":"Бобби Фишер","kasparov":"Гарри Каспаров"}


async def run(args):
    migrate()
    with library_db() as conn:
        games=[dict(r) for r in conn.execute("SELECT * FROM master_games ORDER BY id")]
    cfg=settings()
    choices=defaultdict(list)
    counts=defaultdict(int)
    async with UciEngine.open(cfg.engine_path,cfg.threads,cfg.hash_mb) as engine:
        for game in games:
            side=game["side"]
            if side not in ("white","black"):
                continue
            name=game[side]
            if args.master and args.master.casefold() not in name.casefold():
                continue
            if args.limit and counts[name]>=args.limit:
                continue
            pgn=chess.pgn.read_game(io.StringIO(game["pgn"]))
            if pgn is None or pgn.errors:
                continue
            board=pgn.board()
            previous=None
            game_choices=[]
            for ply,move in enumerate(pgn.mainline_moves(),1):
                if ply>=14 and board.turn==(side=="white") and board.legal_moves.count()>=2:
                    before=await cached(engine,board,args.depth,args.multipv,time_limit=cfg.position_time_limit,strict_depth=True)
                    if before.get("snapshot_complete") is not False and before["depth"]>=args.depth and before.get("mate") is None and abs(before["cp"])<=400:
                        after_board=board.copy()
                        after_board.push(move)
                        after=await cached(engine,after_board,args.depth,args.multipv,time_limit=cfg.position_time_limit,strict_depth=True)
                        if after["depth"]>=args.depth and after.get("snapshot_complete") is not False:
                            quality=grade(before,after,board.turn,move.uci())["strict_accuracy"]
                            choice=analyze_choice(board,ply,move,before["cp"],before.get("mate"),before["top_lines"],
                                                  quality,after.get("pv",[]),before.get("stability",{}).get("score_volatility"),previous)
                            if choice:
                                game_choices.append(choice)
                board.push(move)
                previous=move
            counts[name]+=1
            choices[name].extend(game_choices)
            print(name,counts[name],len(choices[name]),flush=True)
    with library_db() as conn:
        for name,count in counts.items():
            profile=aggregate(choices[name])
            label=next((v for k,v in NAMES.items() if k in name.casefold()),name)
            description=f"Рассчитано по библиотечным партиям. Формула v{VERSION}; глубина {args.depth}, MultiPV={args.multipv}. Не рейтинг."
            conn.execute("""INSERT INTO master_style_baselines(master_name,label_ru,n_games,n_choice_points,dimensions_json,description)
                VALUES(?,?,?,?,?,?) ON CONFLICT(master_name) DO UPDATE SET label_ru=excluded.label_ru,n_games=excluded.n_games,
                n_choice_points=excluded.n_choice_points,dimensions_json=excluded.dimensions_json,description=excluded.description,
                updated_at=CURRENT_TIMESTAMP""",(name,label,count,profile["n_choice_points"],dump(profile["dimensions"]),description))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--depth",type=int,default=16,choices=range(2,33))
    parser.add_argument("--multipv",type=int,default=3,choices=range(2,6))
    parser.add_argument("--master",default="")
    parser.add_argument("--limit",type=int,default=0)
    asyncio.run(run(parser.parse_args()))
