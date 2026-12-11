"""Read-only latency probe for a local, already indexed ChessLab database.

Run from backend: python -m scripts.benchmark_atlas --samples 30
CHESSLAB_DATA selects the database, just as in the application.
"""
import argparse
from statistics import median
from time import perf_counter

import chess

from app.db.database import db
from app.engine.position_features import PositionFeatureExtractor
from app.services.position_atlas import search


def measure(fn, fens):
    times=[]
    for fen in fens:
        start=perf_counter()
        fn(fen)
        times.append((perf_counter()-start)*1000)
    times.sort()
    return round(median(times),3),round(times[min(len(times)-1,int(len(times)*.95))],3)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--samples",type=int,default=30)
    args=parser.parse_args()
    if not 1<=args.samples<=1000:
        parser.error("samples must be in 1..1000")
    with db() as conn:
        count=conn.execute("SELECT count(*) FROM position_index").fetchone()[0]
        fens=[r[0] for r in conn.execute("SELECT fen_sample FROM position_index ORDER BY random() LIMIT ?",(args.samples,))]
    if not fens:
        parser.error("Сначала индексируйте базу в приложении")
    extractor=PositionFeatureExtractor()
    print(f"Позиции: {count}, выборка: {len(fens)}")
    print("Извлечение, медиана / p95, мс:",measure(lambda f:extractor.extract(chess.Board(f)),fens))
    start=perf_counter()
    search(fen=fens[0],limit=6)
    print("Холодный поиск, мс:",round((perf_counter()-start)*1000,3))
    print("Прогретый поиск, медиана / p95, мс:",measure(lambda f:search(fen=f,limit=6),fens))


if __name__=="__main__":
    main()
