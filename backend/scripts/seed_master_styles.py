"""Optional CLI for the same analysis used by the web UI."""
import argparse
import asyncio
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from app.db.database import migrate
from app.services.master_styles import MasterStyleJob,available


async def run(args):
    migrate()
    job=MasterStyleJob()
    names=[m["name"] for m in available() if args.master.casefold() in m["name"].casefold()]
    if not names:
        raise SystemExit("Мастер не найден")
    job.start(names,args.depth,args.multipv)
    await job.task
    print(job.status())
    if job.state["status"]!="completed":
        raise SystemExit(1)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--depth",type=int,default=16,choices=range(2,33))
    p.add_argument("--multipv",type=int,default=3,choices=range(2,6))
    p.add_argument("--master",default="")
    asyncio.run(run(p.parse_args()))
