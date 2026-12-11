"""Depth-aware persistent cache, with conservative legacy promotion."""
import asyncio
import hashlib
import json

from app.config import data_dir, settings
from app.db.database import db, one, rows


def digest(value):
    return hashlib.sha256(json.dumps(value).encode()).hexdigest()


def position_parts(board):
    # Preserve the reversible path and its anchor, but not the move number.
    # The halfmove clock is always retained (search extensions can exceed depth).
    history = board.copy()
    reversible = []
    while history.move_stack:
        last = history.pop()
        if history.is_irreversible(last):
            history.push(last)
            break
        reversible.append(last.uci())
    current = board.fen().split()[:5]
    anchor = history.fen().split()[:5]
    return digest([current, anchor, list(reversed(reversible))]), reversible


def practical_identity(engine):
    return getattr(engine, "cache_identity", engine.identity)


def legacy_key(identity, board, depth, multipv, reversible):
    fen = board.fen()
    fen_key = fen if reversible else " ".join(fen.split()[:4])
    draw_clock = board.halfmove_clock if board.halfmove_clock + depth >= 100 else None
    return digest([identity, depth, multipv, fen_key, draw_clock, reversible])


def legacy_profiles(engine):
    """Recover candidate settings from batch telemetry, not the opaque hashes."""
    if not one("SELECT 1 AS present FROM eval_cache LIMIT 1"):
        return []
    profiles = {}
    try:
        identity = json.loads(engine.identity)
        if not isinstance(identity, list) or len(identity) != 6:
            raise ValueError
    except (ValueError, TypeError):
        return [(engine.identity, None, None)]
    profiles[engine.identity] = set()
    for row in rows("SELECT telemetry FROM jobs WHERE telemetry IS NOT NULL"):
        try:
            settings = json.loads(row["telemetry"])["settings"]
            threads, hash_mb = int(settings["threads"]), int(settings["hash_mb"])
            if not (1 <= threads <= 8 and 16 <= hash_mb <= 1024):
                continue
            old_identity = json.dumps(identity[:4] + [threads, hash_mb], sort_keys=True)
            depths = profiles.setdefault(old_identity, set())
            for field, pv in (("quick_depth", 2), ("deep_depth", 3)):
                depth = int(settings[field])
                if 1 <= depth <= 32:
                    depths.add((depth, pv))
        except (ValueError, TypeError, KeyError, AttributeError):
            continue
    return [(key, depths, None) for key, depths in profiles.items()]


def completed_depth(value, required_lines):
    lines = value.get("top_lines", [])
    if value.get("snapshot_complete") is False or len(lines) < required_lines:
        return 0
    return min([value.get("depth", 0)] + [line.get("depth", 0) for line in lines])


def restrict(value, multipv):
    return {**value, "top_lines": value.get("top_lines", [])[:multipv]}


class ReviewCache:
    def __init__(self, legacy_enabled=None, retry_limit=0):
        self.memory = {}
        self.attempted = {}
        self.legacy = None
        self.legacy_enabled = settings().legacy_cache_enabled if legacy_enabled is None else legacy_enabled
        self.retry_limit = retry_limit

    def find_local(self, identity, position, depth, multipv, strict_depth=False):
        candidates = self.memory.get((identity, position), {})
        eligible = [(d, -pv, value) for (d, pv), value in candidates.items()
                    if (d == depth if strict_depth else d >= depth) and pv >= multipv]
        return max(eligible, key=lambda x: x[:2])[2] if eligible else None

    def remember(self, identity, position, depth, multipv, value):
        self.memory.setdefault((identity, position), {})[(depth, multipv)] = value


def index_pv(conn, identity, position, depth, value, board):
    """Index a bounded prefix of each PV; child hints are NOT evaluations."""
    if board is None:
        return
    for rank, line in enumerate(value.get("top_lines", []), 1):
        moves = line.get("pv", [])
        if len(moves) < 2:
            continue
        replay = board.copy()
        hints = []
        try:
            for offset, token in enumerate(moves, 1):
                replay.push(replay.parse_uci(token))
                if offset <= 4 and offset < len(moves) and not replay.is_game_over():
                    child, _ = position_parts(replay)
                    hints.append((identity, child, position, depth, rank, offset,
                                  json.dumps(moves[offset:])))
        except (ValueError, TypeError):
            continue
        conn.executemany(
            "INSERT INTO eval_pv_hints(engine_key,position_key,root_key,root_depth,rank,offset,pv) "
            "VALUES(?,?,?,?,?,?,?) ON CONFLICT(engine_key,position_key) DO UPDATE SET "
            "root_key=excluded.root_key,root_depth=excluded.root_depth,rank=excluded.rank,"
            "offset=excluded.offset,pv=excluded.pv "
            "WHERE excluded.root_depth>eval_pv_hints.root_depth OR "
            "(excluded.root_depth=eval_pv_hints.root_depth AND excluded.offset<eval_pv_hints.offset)",
            hints,
        )


def save(identity, position, depth, multipv, value, board=None):
    stored = {**value, "pv_indexed": True} if board is not None else value
    with db() as conn:
        fen_key = " ".join(board.fen().split()[:4]) if board is not None else ""
        lines = [{"rank":rank,"cp":line.get("cp"),"mate":line.get("mate"),
                  "pv_uci":line.get("pv",[]),"san":line.get("san","")}
                 for rank,line in enumerate(value.get("top_lines",[]),1)]
        cursor = conn.execute(
            "INSERT INTO eval_cache_v2(engine_key,position_key,depth,multipv,value,fen_key,reversible_hash,engine_id,"
            "cp,mate,pv_json,iterations_json,stability_json,origin) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(engine_key,position_key,depth,multipv) DO UPDATE SET "
            "value=excluded.value,fen_key=excluded.fen_key,cp=excluded.cp,mate=excluded.mate,"
            "pv_json=excluded.pv_json,iterations_json=excluded.iterations_json,stability_json=excluded.stability_json,"
            "origin=excluded.origin WHERE "
            "(json_extract(excluded.value,'$.snapshot_complete')=1 AND "
            "coalesce(json_extract(eval_cache_v2.value,'$.snapshot_complete'),0)<>1) OR "
            "(eval_cache_v2.iterations_json='[]' AND excluded.iterations_json<>'[]' AND eval_cache_v2.keep_for_convergence=0)",
            (identity,position,depth,multipv,json.dumps(stored),fen_key,position,identity,
             value.get("cp"),value.get("mate"),json.dumps(lines),json.dumps(value.get("iterations",[])),
             json.dumps(value.get("stability",{})),value.get("origin","batch")),
        )
        if cursor.rowcount:
            index_pv(conn, identity, position, depth, value, board)


def index_existing(identity, position, depth, multipv, value, board):
    """Lazily index retained v11 values once when their real board is available."""
    if value.get("snapshot_complete") is False:
        return
    with db() as conn:
        # v11/v12 stored only opaque position hashes. Materialize FEN and
        # structured lines lazily when a real board is available again.
        lines = [{"rank":rank,"cp":line.get("cp"),"mate":line.get("mate"),
                  "pv_uci":line.get("pv",[]),"san":line.get("san","")}
                 for rank,line in enumerate(value.get("top_lines",[]),1)]
        conn.execute("UPDATE eval_cache_v2 SET fen_key=?,pv_json=? WHERE engine_key=? AND position_key=? "
                     "AND depth=? AND multipv=? AND fen_key=''",
                     (" ".join(board.fen().split()[:4]),json.dumps(lines),identity,position,depth,multipv))
        if value.get("pv_indexed"):
            return
        updated = conn.execute(
            "UPDATE eval_cache_v2 SET value=json_set(value,'$.pv_indexed',json('true')) "
            "WHERE engine_key=? AND position_key=? AND depth=? AND multipv=? "
            "AND coalesce(json_extract(value,'$.pv_indexed'),0)=0",
            (identity, position, depth, multipv),
        )
        if updated.rowcount:
            index_pv(conn, identity, position, depth, value, board)


def pv_hint(identity, position):
    row = one("SELECT root_depth,rank,offset,pv FROM eval_pv_hints "
              "WHERE engine_key=? AND position_key=?", (identity, position))
    if row:
        return {**row, "pv": json.loads(row["pv"])}
    return None


def find_legacy(engine, board, depth, multipv, reversible, local):
    if not local.legacy_enabled:
        return None
    if local.legacy is None:
        local.legacy = legacy_profiles(engine)
    candidates = {}
    for identity, depths, _ in local.legacy:
        for d, pv in (depths or set()) | {(depth, multipv)}:
            if d < depth or pv < multipv:
                continue
            # Old keys omitted some nonzero clocks; never promote those ambiguous entries.
            if not reversible and board.halfmove_clock and board.halfmove_clock + d < 100:
                continue
            candidates[legacy_key(identity, board, d, pv, reversible)] = (d, pv)
    if not candidates:
        return None
    best = None
    keys = list(candidates)
    for start in range(0, len(keys), 400):
        chunk = keys[start:start + 400]
        for row in rows("SELECT key,value FROM eval_cache WHERE key IN (" +
                        ",".join("?" for _ in chunk) + ")", chunk):
            d, pv = candidates[row["key"]]
            value = json.loads(row["value"])
            actual = completed_depth(value, 0 if board.is_game_over() else min(pv, board.legal_moves.count()))
            if actual >= d and (best is None or (actual, -pv) > (best[0], -best[1])):
                best = (actual, pv, value)
    return best


# One owner per exact request and event loop. Waiters never cancel the owner.
_inflight = {}


async def cached(engine, board, depth, multipv=1, observe=None, time_limit=0, local=None, strict_depth=False, bypass=False, origin=None):
    local = local if local is not None else ReviewCache()
    identity = practical_identity(engine)
    position, reversible = position_parts(board)
    terminal = board.is_game_over()
    required_lines = 0 if terminal else min(multipv, board.legal_moves.count())
    request = (identity, position, depth, multipv, time_limit, local.retry_limit, strict_depth)
    if bypass:
        return await engine.evaluate(board, depth, multipv, observe=observe, time_limit=time_limit)

    def hit(value, source):
        if observe:
            observe({"source": "cache", "cache_source": source, "depth": value.get("depth"),
                     "completed_depth": completed_depth(value, required_lines)})
        return restrict(value, multipv)

    def remember(value):
        actual = completed_depth(value, required_lines)
        if actual > 0:
            local.remember(identity, position, actual, multipv, value)
        if 0 < actual < depth:
            local.attempted[request] = value

    value = local.find_local(identity, position, depth, multipv, strict_depth)
    if value is not None:
        return hit(value, "local")
    if request in local.attempted:
        return hit(local.attempted[request], "partial_local")
    row = one(
        "SELECT depth,multipv,value,fen_key FROM eval_cache_v2 WHERE engine_key=? AND position_key=? " +
        ("AND depth=? " if strict_depth else "AND depth>=? ") + "AND multipv>=? ORDER BY depth DESC,multipv ASC LIMIT 1",
        (identity, position, depth, multipv),
    )
    if row:
        value = json.loads(row["value"])
        if not row["fen_key"] or not value.get("pv_indexed"):
            index_existing(identity, position, row["depth"], row["multipv"], value, board)
        local.remember(identity, position, row["depth"], row["multipv"], value)
        return hit(value, "sqlite")
    old = None if strict_depth else find_legacy(engine, board, depth, multipv, reversible, local)
    if old:
        actual, pv, value = old
        save(identity, position, actual, pv, value, board)
        local.remember(identity, position, actual, pv, value)
        return hit(value, "legacy")

    loop = asyncio.get_running_loop()
    key = (loop, str(data_dir().resolve()), *request)
    while key in _inflight:
        future = _inflight[key]
        if observe:
            observe({"source": "waiting", "singleflight_wait": True})
        status, value = await asyncio.shield(future)
        if status == "ok":
            remember(value)
            return hit(value, "singleflight")
        if status == "error":
            raise value
        # Owner was cancelled, so the still-active waiter may take ownership.
    future = loop.create_future()
    _inflight[key] = future
    status, shared = "cancelled", None
    latest = None

    def checkpoint(value):
        nonlocal latest
        actual = completed_depth(value, required_lines)
        if actual > 0 and actual >= completed_depth(latest or {}, required_lines):
            latest = value

    def persist(value):
        actual = completed_depth(value, required_lines)
        if actual > 0:
            save(identity, position, actual, multipv, value, board)
            local.remember(identity, position, actual, multipv, value)
            if actual < depth and observe:
                observe({"partial_saved": True, "completed_depth": actual})

    try:
        # A prior partial result is useful as a fallback, not a completed target.
        previous = one(
            "SELECT value FROM eval_cache_v2 WHERE engine_key=? AND position_key=? "
            "AND depth<? AND multipv>=? ORDER BY depth DESC,multipv ASC LIMIT 1",
            (identity, position, depth, multipv),
        )
        best = restrict(json.loads(previous["value"]), multipv) if previous else None
        hint = pv_hint(identity, position) if observe else None
        if observe:
            event = {"source": "terminal" if terminal else "engine"}
            if hint:
                event["pv_hint"] = hint
            if best:
                event["previous_depth"] = best.get("depth")
            observe(event)
        # Retry immediately on the same engine, with a bounded additional budget.
        # UCI starts iterative deepening again but the live TT remains available.
        for attempt in range(1 + (local.retry_limit if time_limit else 0)):
            latest = None
            kwargs = {}
            if origin is not None:
                kwargs["origin"] = origin
            if observe:
                kwargs["observe"] = observe
            if time_limit or observe:
                kwargs["time_limit"] = time_limit
            if getattr(engine, "supports_iteration_callback", False):
                kwargs["on_iteration"] = checkpoint
            try:
                search = engine.evaluate(board, depth, multipv, **kwargs)
                # Scheduler budgets actual UCI execution; queue time is separate.
                result = await search if getattr(engine,"manages_search_timeout",False) else await asyncio.wait_for(
                    search,(time_limit + 30) if time_limit else 300,
                )
            except (asyncio.CancelledError, Exception):
                if latest is not None:
                    persist(latest)
                raise
            checkpoint(result)
            actual = completed_depth(result, required_lines)
            persist(result)
            if best is None or actual >= completed_depth(best, required_lines):
                best = result
            if actual >= depth:
                break
            if attempt < local.retry_limit and time_limit and observe:
                observe({"source": "engine", "retry": True, "completed_depth": actual})
        remember(best)
        if observe:
            observe({"depth": best.get("depth"), "completed_depth": completed_depth(best, required_lines)})
        status, shared = "ok", best
        return restrict(best, multipv)
    except TimeoutError as exc:
        error = TimeoutError(f"UCI не завершил поиск (глубина {depth})")
        status, shared = "error", error
        raise error from exc
    except Exception as exc:
        status, shared = "error", exc
        raise
    finally:
        _inflight.pop(key, None)
        if not future.done():
            future.set_result((status, shared))


def cache_stats():
    with db() as conn:
        counts = dict(conn.execute("SELECT count(*) AS entries,coalesce(sum(keep_for_convergence),0) AS protected,"
            "coalesce(sum(length(value)+length(iterations_json)+length(stability_json)),0) AS payload_bytes FROM eval_cache_v2").fetchone())
        counts["legacy"] = conn.execute("SELECT count(*) FROM eval_cache").fetchone()[0]
        counts["pv_hints"] = conn.execute("SELECT count(*) FROM eval_pv_hints").fetchone()[0]
        return counts


def compact_cache():
    with db() as conn:
        result = conn.execute("DELETE FROM eval_cache_v2 AS low WHERE low.keep_for_convergence=0 AND EXISTS ("
            "SELECT 1 FROM eval_cache_v2 AS high WHERE high.engine_key=low.engine_key AND "
            "high.position_key=low.position_key AND high.depth>=low.depth AND high.multipv>=low.multipv AND "
            "(high.depth>low.depth OR high.multipv>low.multipv))")
        return {"deleted":result.rowcount}
