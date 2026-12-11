"""Maia policy via Lc0 UCI verbose root priors, not WDL or visit counts."""
import asyncio
import re
import shutil
from pathlib import Path

import chess
import chess.engine

POLICY=re.compile(r"^\s*(?:info string\s+)?([a-h][1-8][a-h][1-8][qrbn]?)\b.*?\bP:\s*([0-9]+(?:\.[0-9]+)?)\s*%")


def parse_policy(board,messages):
    result={}
    for message in messages:
        match=POLICY.search(message)
        if not match:
            continue
        try:
            move=board.parse_uci(match[1])
        except ValueError:
            continue
        p=float(match[2])/100
        if 0<=p<=1:
            result[move.uci()]=p
    return sorted((dict(uci=k,probability=v) for k,v in result.items()),key=lambda x:(-x["probability"],x["uci"]))


class MaiaAdapter:
    def __init__(self,config):
        self.config=config

    def availability(self):
        path=self.config.maia_engine_path
        weights=self.config.maia_weights_path
        if not path or not (shutil.which(path) or Path(path).is_file()):
            return "Не найден исполняемый файл lc0."
        if not weights or not Path(weights).is_file():
            return "Не найден файл весов Maia."
        return None

    async def _search(self,board):
        executable=shutil.which(self.config.maia_engine_path) or self.config.maia_engine_path
        transport,protocol=await chess.engine.popen_uci([executable,"--weights="+str(Path(self.config.maia_weights_path).resolve())])
        try:
            options={}
            if "VerboseMoveStats" in protocol.options:
                options["VerboseMoveStats"]=True
            if "Threads" in protocol.options:
                options["Threads"]=1
            if "PolicyTemperature" in protocol.options:
                options["PolicyTemperature"]="1.0"
            if "Noise" in protocol.options:
                options["Noise"]=False
            if "Temperature" in protocol.options:
                options["Temperature"]=0
            await protocol.configure(options)
            messages=[]
            analysis=await protocol.analysis(board,chess.engine.Limit(nodes=1),info=chess.engine.INFO_ALL)
            with analysis:
                async for info in analysis:
                    if info.get("string"):
                        messages.append(info["string"])
                best=await analysis.wait()
            return best.move,parse_policy(board,messages)
        finally:
            try:
                await asyncio.wait_for(protocol.quit(),3)
            except (OSError,TimeoutError,chess.engine.EngineError):
                transport.close()

    async def predict_human_moves(self,board,top_k=5):
        if not 1<=top_k<=100:
            raise ValueError("Число вариантов должно быть от 1 до 100")
        reason=self.availability()
        if reason or board.is_game_over():
            return dict(available=False,status="fallback",reason=reason or "Партия завершена.",moves=[],best_move=None)
        try:
            best,policy=await asyncio.wait_for(self._search(board),25)
            if best is None or best not in board.legal_moves:
                raise ValueError("Lc0 не вернул легальный ход")
            return dict(available=True,status="ready" if policy else "policy_unavailable",
                        reason=None if policy else "Lc0 не передал значения policy через UCI.",
                        moves=policy[:top_k],best_move=best.uci(),policy_mass=round(sum(x["probability"] for x in policy),4),
                        source="lc0_policy_nodes_1")
        except (OSError,TimeoutError,chess.engine.EngineError,ValueError) as exc:
            return dict(available=False,status="fallback",reason=f"Maia недоступна: {exc}",moves=[],best_move=None)
