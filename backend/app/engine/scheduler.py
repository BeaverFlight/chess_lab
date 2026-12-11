"""Single event-loop owner of all long-lived UCI processes."""
import asyncio
import itertools
import os
from contextlib import asynccontextmanager
from dataclasses import dataclass

from app.engine.uci_manager import UciEngine
from app.engine.eval_cache import position_parts, practical_identity, completed_depth, save

P0, P1, P2, P3 = range(4)
_instances = {}


def budget(config):
    from app.engine.jobs import cpu_budget
    cpu = cpu_budget()
    limit = min(cpu, config.max_total_threads)
    threads = min(config.threads, max(1,limit-1))
    workers = min(config.workers, (limit-1)//threads)
    return workers, threads, limit


@dataclass
class WorkerSlot:
    id: int
    path: str
    threads: int
    hash_mb: int
    context: object = None
    engine: object = None
    task: object = None
    priority: int | None = None
    affinity: object = None

    async def close(self):
        ctx, self.context = self.context, None
        self.engine = None
        if ctx is not None:
            await ctx.__aexit__(None,None,None)

    async def get(self, path=None):
        path = path or self.path
        protocol = getattr(self.engine,"protocol",None)
        if self.engine is not None and (path != self.path or
                (protocol is not None and protocol.returncode.done())):
            await self.close()
        self.path = path
        if self.engine is None:
            ctx = UciEngine.open(path,self.threads,self.hash_mb)
            self.engine = await ctx.__aenter__()
            self.context = ctx
        return self.engine


class EngineScheduler:
    def __init__(self):
        self.queue = asyncio.PriorityQueue()
        self.seq = itertools.count()
        self.changed = asyncio.Event()
        self.configure_lock = asyncio.Lock()
        self.live_lock = asyncio.Lock()
        self.live_generation = 0
        self.slots = []
        self.live_slot = None
        self.key = None
        self.benchmark_config = None
        self.dispatcher = None
        self.closed = False
        self.affinity = {}
        self.flights = {}
        self.pending = {}
        self.loop = asyncio.get_running_loop()
        _instances[self.loop] = self

    async def configure(self, config):
        if self.closed:
            raise RuntimeError("Диспетчер остановлен")
        config = self.benchmark_config or config
        n,t,limit = budget(config)
        key = (config.engine_path,n,t,config.hash_mb,limit)
        async with self.configure_lock:
            if self.key == key:
                return
            # Drain old requests before swapping pools. No overlapping resource budgets.
            while self.pending or any(s.task for s in self.slots) or (self.live_slot and self.live_slot.task):
                await asyncio.sleep(.02)
            await asyncio.gather(*(s.close() for s in self.slots + ([self.live_slot] if self.live_slot else [])))
            self.slots = [WorkerSlot(i+1,config.engine_path,t,config.hash_mb) for i in range(n)]
            self.live_slot = WorkerSlot(0,config.engine_path,1,config.hash_mb)
            self.affinity.clear()
            self.key = key
            if self.dispatcher is None:
                self.dispatcher = asyncio.create_task(self._dispatch())

    async def submit(self, config, operation, priority=P2, affinity=None, path=None, key=None):
        if priority == P0:
            return await self.live(config,operation)
        await self.configure(config)
        if not self.slots:
            raise ValueError("Нет свободного бюджета для фонового анализа")
        # Only identical plain searches share results. Calls with observers are independent.
        flight = (self.key,priority,path,key) if key is not None else None
        record = self.flights.get(flight) if flight else None
        if record is None or record[0].done():
            future = self.loop.create_future()
            record = [future,0,None]
            if flight:
                self.flights[flight] = record
            seq = next(self.seq)
            self.pending[seq] = priority
            self.queue.put_nowait((priority,seq,record,operation,affinity,path or config.engine_path))
            self.changed.set()
        record[1] += 1
        try:
            return await asyncio.shield(record[0])
        finally:
            record[1] -= 1
            if not record[1]:
                if flight and self.flights.get(flight) is record:
                    self.flights.pop(flight,None)
                if not record[0].done():
                    record[0].cancel()
                    if record[2]:
                        record[2].cancel()
                self.changed.set()

    async def _dispatch(self):
        while True:
            await self.changed.wait()
            self.changed.clear()
            deferred = []
            while not self.queue.empty():
                entry = self.queue.get_nowait()
                self.queue.task_done()
                priority,seq,record,operation,affinity,path = entry
                if record[0].done():
                    self.pending.pop(seq,None)
                    continue
                bound = self.affinity.get(affinity)
                available = [s for s in self.slots if s.task is None and
                             (bound is None or s.id == bound)]
                if affinity is not None and bound is None:
                    reserved = set(self.affinity.values())
                    available.sort(key=lambda s:s.id in reserved)
                slot = next(iter(available),None)
                if slot is None:
                    deferred.append(entry)
                    continue
                self.pending.pop(seq,None)
                if affinity is not None:
                    self.affinity[affinity] = slot.id
                slot.priority,slot.affinity = priority,affinity
                task = slot.task = record[2] = asyncio.create_task(self._run(slot,record,operation,path))
                task.add_done_callback(lambda task,s=slot: self._done(s,task))
            for entry in deferred:
                self.queue.put_nowait(entry)

    def _done(self,slot,task):
        if not task.cancelled():
            task.exception()
        if slot.task is task:
            slot.task = slot.priority = slot.affinity = None
        self.changed.set()

    async def _run(self,slot,record,operation,path):
        try:
            value = await operation(await slot.get(path))
            if not record[0].done():
                record[0].set_result(value)
        except asyncio.CancelledError:
            if not record[0].done():
                record[0].cancel()
            await slot.close()
            raise
        except Exception as exc:
            try:
                await slot.close()
            finally:
                if not record[0].done():
                    record[0].set_exception(exc)

    async def live(self,config,operation):
        self.live_generation += 1
        generation = self.live_generation
        async with self.live_lock:
            if self.live_slot and self.live_slot.task and not self.live_slot.task.done():
                self.live_slot.task.cancel()
                await asyncio.gather(self.live_slot.task,return_exceptions=True)
        # A configuration change must not make the live board wait for a batch.
        # Apply the new resource layout at the next idle boundary.
        if self.key is None or not (self.pending or any(s.task for s in self.slots)):
            await self.configure(config)
        async with self.live_lock:
            if generation != self.live_generation:
                raise asyncio.CancelledError
            slot = self.live_slot
            if slot.task and not slot.task.done():
                slot.task.cancel()
                await asyncio.gather(slot.task,return_exceptions=True)
            if generation != self.live_generation:
                raise asyncio.CancelledError
            async def run():
                try:
                    return await operation(await slot.get(config.engine_path))
                except asyncio.CancelledError:
                    # UciEngine drains bestmove before reuse.
                    raise
                except Exception:
                    await slot.close()
                    raise
            task = slot.task = asyncio.create_task(run())
            slot.priority = P0
        try:
            return await task
        finally:
            if slot.task is task:
                slot.task = slot.priority = None

    async def stream(self,board,config,depth,show_threat=False):
        import chess
        updates = asyncio.Queue()
        async def operation(engine):
            threat = None
            if show_threat and not board.is_check() and not board.is_game_over():
                passed = board.copy()
                passed.push(chess.Move.null())
                passed.clear_stack()
                value = await engine.evaluate(passed,min(depth,8))
                threat = next(iter(value["pv"]),None)
            latest = None
            required = 0 if board.is_game_over() else min(config.multipv,board.legal_moves.count())
            def emit(v):
                nonlocal latest
                actual = completed_depth(v,required)
                if actual and (latest is None or actual >= latest["depth"]):
                    latest = v
                updates.put_nowait({**v,"threat_move":threat})
            try:
                value = await engine.evaluate(board,depth,config.multipv,on_iteration=emit,
                                              origin="live")
                emit(value)
            finally:
                if latest is not None:
                    actual = completed_depth(latest,required)
                    save(practical_identity(engine),position_parts(board)[0],actual,config.multipv,latest,board)
        async def producer():
            try:
                await self.live(config,operation)
            except asyncio.CancelledError:
                pass
            except Exception as exc:
                updates.put_nowait({"error":str(exc)})
            finally:
                updates.put_nowait(None)
        task = asyncio.create_task(producer())
        try:
            while (value := await updates.get()) is not None:
                yield value
        finally:
            task.cancel()
            await asyncio.gather(task,return_exceptions=True)

    def status(self):
        slots = ([self.live_slot] if self.live_slot else []) + self.slots
        from app.engine.jobs import cpu_budget
        return dict(logical_cpus=cpu_budget(),max_total_threads=self.key[-1] if self.key else 0,
            total_threads=sum(s.threads for s in slots),total_hash_mb=sum(s.hash_mb for s in slots),
            queue={p:list(self.pending.values()).count(p) for p in range(4)},
            slots=[dict(id=s.id,threads=s.threads,hash_mb=s.hash_mb,priority=s.priority,
                        active=s.task is not None,affinity=str(s.affinity) if s.affinity is not None else None,
                        runtime=getattr(s.engine,"runtime",None)) for s in slots])

    async def close(self):
        self.closed = True
        _instances.pop(self.loop,None)
        if self.dispatcher:
            self.dispatcher.cancel()
            await asyncio.gather(self.dispatcher,return_exceptions=True)
        while not self.queue.empty():
            entry = self.queue.get_nowait()
            entry[2][0].cancel()
            self.queue.task_done()
        slots = ([self.live_slot] if self.live_slot else [])+self.slots
        tasks = [s.task for s in slots if s.task]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)
        await asyncio.gather(*(s.close() for s in slots),return_exceptions=True)


class ScheduledEngine:
    supports_iteration_callback = True
    manages_search_timeout = True

    def __init__(self,scheduler,config,priority,affinity,path,metadata):
        self.scheduler,self.config,self.priority,self.affinity,self.path = scheduler,config,priority,affinity,path
        self.identity,self.cache_identity,self.runtime = metadata

    async def evaluate(self,board,depth,multipv=1,**kwargs):
        board = board.copy()
        kwargs.setdefault("origin",{P1:"ai",P2:"batch",P3:"refinement"}[self.priority])
        key = None if kwargs.get("observe") or kwargs.get("on_iteration") else (
            position_parts(board)[0],depth,multipv,kwargs.get("time_limit",0),kwargs["origin"])
        async def search(engine):
            limit = kwargs.get("time_limit",0)
            return await asyncio.wait_for(engine.evaluate(board,depth,multipv,**kwargs),
                                          limit+30 if limit else 300)
        return await self.scheduler.submit(self.config,search,
                                           self.priority,self.affinity,self.path,key)

    async def compare_moves(self,board,limit,move):
        async def compare(engine):
            best = await engine.protocol.analyse(board,limit)
            played = await engine.protocol.analyse(board,limit,root_moves=[move])
            return best,played
        return await self.scheduler.submit(self.config,compare,self.priority,self.affinity,self.path)

    async def clear_and_evaluate(self,board,depth,multipv):
        async def cold(engine):
            if "Clear Hash" in engine.protocol.options:
                await engine.protocol.configure({"Clear Hash":None})
            return await engine.evaluate(board,depth,multipv,origin="benchmark")
        return await self.scheduler.submit(self.config,cold,self.priority,self.affinity,self.path)

    async def sparring_move(self,board,requested_elo,custom=False):
        return await self.scheduler.submit(self.config,lambda e:e.sparring_move(board,requested_elo,custom),
                                           self.priority,self.affinity,self.path)


@asynccontextmanager
async def engine_session(config,priority=P1,affinity=None,path=None,scheduler=None):
    scheduler = scheduler or _instances.get(asyncio.get_running_loop())
    path = path or config.engine_path
    if scheduler is None:
        # Standalone scripts/tests without an application lifespan.
        async with UciEngine.open(path,config.threads,config.hash_mb) as engine:
            yield engine
        return
    async def metadata(e):
        return getattr(e,"identity",""),getattr(e,"cache_identity",getattr(e,"identity","")),getattr(e,"runtime",{})
    data = await scheduler.submit(config,metadata,priority,affinity,path)
    try:
        yield ScheduledEngine(scheduler,config,priority,affinity,path,data)
    finally:
        scheduler.affinity.pop(affinity,None)
