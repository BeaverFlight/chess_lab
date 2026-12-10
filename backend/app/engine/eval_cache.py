"""Depth-aware persistent cache, with conservative legacy promotion."""
import asyncio
import hashlib
import json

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
    if len(lines) < required_lines:
        return 0
    return min([value.get("depth", 0)] + [line.get("depth", 0) for line in lines])


def restrict(value, multipv):
    return {**value, "top_lines": value.get("top_lines", [])[:multipv]}


class ReviewCache:
    def __init__(self):
        self.memory = {}
        self.legacy = None

    def find_local(self, identity, position, depth, multipv):
        candidates = self.memory.get((identity, position), {})
        eligible = [(d, -pv, value) for (d, pv), value in candidates.items()
                    if d >= depth and pv >= multipv]
        return max(eligible, key=lambda x: x[:2])[2] if eligible else None

    def remember(self, identity, position, depth, multipv, value):
        self.memory.setdefault((identity, position), {})[(depth, multipv)] = value


def save(identity, position, depth, multipv, value):
    with db() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO eval_cache_v2(engine_key,position_key,depth,multipv,value) "
            "VALUES(?,?,?,?,?)", (identity, position, depth, multipv, json.dumps(value)),
        )


def find_legacy(engine, board, depth, multipv, reversible, local):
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


async def cached(engine, board, depth, multipv=1, observe=None, time_limit=0, local=None):
    local = local if local is not None else ReviewCache()
    identity = practical_identity(engine)
    position, reversible = position_parts(board)
    terminal = board.is_game_over()
    required_lines = 0 if terminal else min(multipv, board.legal_moves.count())

    def hit(value, source):
        if observe:
            observe({"source": "cache", "cache_source": source, "depth": value.get("depth")})
        return restrict(value, multipv)

    value = local.find_local(identity, position, depth, multipv)
    if value is not None:
        return hit(value, "local")
    row = one(
        "SELECT depth,multipv,value FROM eval_cache_v2 WHERE engine_key=? AND position_key=? "
        "AND depth>=? AND multipv>=? ORDER BY depth DESC,multipv ASC LIMIT 1",
        (identity, position, depth, multipv),
    )
    if row:
        value = json.loads(row["value"])
        local.remember(identity, position, row["depth"], row["multipv"], value)
        return hit(value, "sqlite")
    old = find_legacy(engine, board, depth, multipv, reversible, local)
    if old:
        actual, pv, value = old
        save(identity, position, actual, pv, value)
        local.remember(identity, position, actual, pv, value)
        return hit(value, "legacy")

    if observe:
        observe({"source": "terminal" if terminal else "engine"})
        try:
            result = await asyncio.wait_for(
                engine.evaluate(board, depth, multipv, observe=observe, time_limit=time_limit),
                (time_limit + 30) if time_limit else 300,
            )
        except TimeoutError as exc:
            raise TimeoutError(f"UCI не завершил поиск (глубина {depth})") from exc
        observe({"depth": result.get("depth")})
    elif time_limit:
        result = await engine.evaluate(board, depth, multipv, time_limit=time_limit)
    else:
        result = await engine.evaluate(board, depth, multipv)
    actual = completed_depth(result, required_lines)
    if actual >= depth:
        save(identity, position, actual, multipv, result)
        local.remember(identity, position, actual, multipv, result)
    return result
