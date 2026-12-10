import asyncio
import json
import shutil
from contextlib import asynccontextmanager
from pathlib import Path

import chess
import chess.engine

from app.engine.convergence import Convergence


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


class CompletedIteration:
    """Capture a complete, exact, ordered MultiPV iteration from UCI info."""
    def __init__(self, board, multipv):
        self.board = board
        self.count = min(multipv, board.legal_moves.count())
        self.pending = []
        self.depth = 0
        self.best = None

    def feed(self, info):
        if not {"depth", "score", "pv"} <= info.keys():
            return None
        rank, depth = info.get("multipv", 1), info["depth"]
        if rank == 1:
            self.pending = []
            self.depth = depth
        if (depth <= 0 or depth != self.depth or rank != len(self.pending) + 1
                or rank > self.count or info.get("upperbound") or info.get("lowerbound")
                or not info["pv"]):
            self.pending = []
            return None
        first = info["pv"][0]
        if first not in self.board.legal_moves or any(
            item["pv"][0] == first.uci() for item in self.pending
        ):
            self.pending = []
            return None
        self.pending.append(pack(self.board, info))
        if len(self.pending) != self.count:
            return None
        lines = list(self.pending)
        self.pending = []
        snapshot = {**lines[0], "top_lines": lines, "snapshot_complete": True}
        if self.best is None or depth >= self.best["depth"]:
            self.best = snapshot
            return snapshot
        return None


class UciEngine:
    supports_iteration_callback = True
    def __init__(self, protocol, identity, runtime=None):
        self.protocol = protocol
        self.identity = identity
        # Threads and Hash affect search cost, not practical cache compatibility.
        self.cache_identity = json.dumps(json.loads(identity)[:4], sort_keys=True)
        self.runtime = runtime or {}

    @classmethod
    @asynccontextmanager
    async def open(cls, path, threads=1, hash_mb=64):
        resolved = shutil.which(path) or path
        try:
            transport, protocol = await asyncio.wait_for(chess.engine.popen_uci(resolved), 15)
        except (OSError, TimeoutError, chess.engine.EngineError) as exc:
            raise ValueError("Не удалось запустить UCI-движок. Проверьте путь в настройках.") from exc
        try:
            configured = {
                k: v for k, v in {"Threads": threads, "Hash": hash_mb}.items()
                if k in protocol.options
            }
            await asyncio.wait_for(protocol.configure(configured), 15)
            await asyncio.wait_for(protocol.ping(), 15)
            stat = Path(resolved).stat()
            identity = json.dumps(
                [
                    protocol.id,
                    str(Path(resolved).resolve()),
                    stat.st_size,
                    stat.st_mtime_ns,
                    threads,
                    hash_mb,
                ],
                sort_keys=True,
            )
            yield cls(protocol, identity, {
                "pid": transport.get_pid(),
                "name": protocol.id.get("name", "UCI"),
                "path": str(Path(resolved).resolve()),
                "threads": configured.get("Threads"),
                "hash_mb": configured.get("Hash"),
            })
        finally:
            try:
                await asyncio.wait_for(protocol.quit(), 3)
            except (TimeoutError, chess.engine.EngineError):
                pass
            finally:
                transport.close()

    async def sparring_move(self, board, requested_elo, custom=False):
        options = self.protocol.options
        overrides = {}
        effective = None
        if "UCI_Elo" in options and "UCI_LimitStrength" in options:
            spec = options["UCI_Elo"]
            effective = max(spec.min, min(spec.max, requested_elo))
            overrides = {"UCI_LimitStrength": True, "UCI_Elo": effective}
        elif not custom:
            raise ValueError("Движок не поддерживает ограничение силы UCI")
        result = await self.protocol.play(board, chess.engine.Limit(time=0.22), options=overrides)
        return result.move, effective

    async def evaluate(self, board, depth, multipv=1, observe=None, time_limit=0,
                       on_iteration=None, origin="batch"):
        if board.is_game_over():
            outcome = board.outcome()
            sign = 0 if outcome.winner is None else (1 if outcome.winner else -1)
            return {
                "cp": sign * 100000,
                "mate": 0 if board.is_checkmate() else None,
                "depth": depth,
                "pv": [],
                "top_lines": [],
                "san": "",
                "snapshot_complete": True,
            }
        limit = chess.engine.Limit(depth=depth, time=time_limit or None)
        tracker = CompletedIteration(board, multipv)
        trace = Convergence()
        analysis = await self.protocol.analysis(board, limit, multipv=multipv)
        try:
            with analysis:
                async for info in analysis:
                    snapshot = tracker.feed(info)
                    if snapshot is not None:
                        trace.feed(snapshot,info)
                        if on_iteration:
                            on_iteration({**snapshot,**trace.export(),"origin":origin})
                    if observe and info.get("multipv", 1) == 1:
                        observe({k:info[k] for k in ("depth","seldepth","nodes","nps","time","hashfull") if k in info})
                await analysis.wait()
        except asyncio.CancelledError:
            analysis.stop()
            try:
                await asyncio.wait_for(analysis.wait(),3)
            except (TimeoutError,chess.engine.EngineError):
                self.protocol.transport.close()
            raise
        if tracker.best is not None:
            return {**tracker.best,**trace.export(),"origin":origin}
        # A very short search might not emit even one complete iteration.
        # Return provisional feedback, but never persist it as a usable evaluation.
        lines = [pack(board, info) for info in analysis.multipv
                 if "score" in info and info.get("pv")]
        if not lines:
            raise chess.engine.EngineError("UCI не вернул оценку позиции")
        return {**lines[0], "top_lines": lines, "snapshot_complete": False}


class LiveEngine:
    def __init__(self):
        self.lock = asyncio.Lock()
        self.context = self.engine = self.key = self.analysis = None
        self.generation = 0

    async def close(self):
        if self.analysis:
            self.analysis.stop()
            self.analysis = None
        if self.context:
            await self.context.__aexit__(None, None, None)
            self.context = self.engine = None

    async def stream(self, board, config, depth, show_threat=False):
        key = (config.engine_path, config.threads, config.hash_mb)
        async with self.lock:
            self.generation += 1
            generation = self.generation
            if self.analysis:
                self.analysis.stop()
            if self.engine is None or self.key != key or self.engine.protocol.returncode.done():
                await self.close()
                context = UciEngine.open(*key)
                self.engine = await context.__aenter__()
                self.context, self.key = context, key
            engine = self.engine
            if board.is_game_over():
                yield await engine.evaluate(board, depth)
                return
            threat = None
            if show_threat and not board.is_check():
                passed = board.copy()
                passed.push(chess.Move.null())
                passed.clear_stack()
                value = await engine.evaluate(passed, min(8, depth))
                threat = next(iter(value["pv"]), None)
            analysis = await engine.protocol.analysis(
                board, chess.engine.Limit(depth=depth), multipv=config.multipv
            )
            self.analysis = analysis
        try:
            async for info in analysis:
                if generation != self.generation:
                    break
                if "pv" in info and "score" in info:
                    lines = [
                        pack(board, line)
                        for line in analysis.multipv
                        if line.get("pv") and "score" in line
                    ]
                    if lines:
                        yield {**lines[0], "top_lines": lines, "threat_move": threat}
        finally:
            analysis.stop()
            if self.analysis is analysis:
                self.analysis = None
