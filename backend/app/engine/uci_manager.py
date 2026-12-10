import asyncio
import json
import shutil
from contextlib import asynccontextmanager
from pathlib import Path

import chess
import chess.engine


def pack(board, info):
    score = info["score"].white()
    line = info.get("pv", [])[:16]
    return {
        "cp": score.score(mate_score=100000),
        "mate": score.mate(),
        "depth": info.get("depth", 0),
        "pv": [m.uci() for m in line],
        "san": board.variation_san(line) if line else "",
    }


class UciEngine:
    def __init__(self, protocol, identity):
        self.protocol = protocol
        self.identity = identity

    @classmethod
    @asynccontextmanager
    async def open(cls, path):
        resolved = shutil.which(path) or path
        try:
            transport, protocol = await asyncio.wait_for(chess.engine.popen_uci(resolved), 15)
        except (OSError, TimeoutError, chess.engine.EngineError) as exc:
            raise ValueError("Не удалось запустить UCI-движок. Проверьте путь в настройках.") from exc
        try:
            stat = Path(resolved).stat()
            identity = json.dumps(
                [protocol.id, str(Path(resolved).resolve()), stat.st_size, stat.st_mtime_ns],
                sort_keys=True,
            )
            yield cls(protocol, identity)
        finally:
            try:
                await asyncio.wait_for(protocol.quit(), 3)
            except (TimeoutError, chess.engine.EngineError):
                pass
            finally:
                transport.close()

    async def evaluate(self, board, depth):
        if board.is_game_over():
            outcome = board.outcome()
            sign = 0 if outcome.winner is None else (1 if outcome.winner else -1)
            return {
                "cp": sign * 100000,
                "mate": 0 if board.is_checkmate() else None,
                "depth": depth,
                "pv": [],
                "san": "",
            }
        info = await self.protocol.analyse(board, chess.engine.Limit(depth=depth))
        return pack(board, info)


class LiveEngine:
    def __init__(self):
        self.lock = asyncio.Lock()

    async def stream(self, board, config, depth):
        async with self.lock, UciEngine.open(config.engine_path) as engine:
            if board.is_game_over():
                yield await engine.evaluate(board, depth)
                return
            with await engine.protocol.analysis(board, chess.engine.Limit(depth=depth)) as analysis:
                async for info in analysis:
                    if "score" in info and "pv" in info:
                        yield pack(board, info)
