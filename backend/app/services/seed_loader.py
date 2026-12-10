"""Versioned, repeatable loading of immutable training content."""

import json
from pathlib import Path

import chess

from app.config import ROOT

SEED_DIR = ROOT / "backend" / "seeds"
PUZZLE_FIELDS = (
    "external_id",
    "fen",
    "line_uci",
    "themes",
    "rating",
    "source",
    "prompt",
    "explanation",
)
PACKS = {
    "starter_puzzles": ("lib_puzzles", "external_id"),
    "endgame_gym": ("endgame_lessons", "slug"),
    "exchange_drills": ("exchange_drills", "slug"),
    "blunder_drills": ("blunder_drills", "slug"),
    "prophylaxis_drills": ("prophylaxis_drills", "slug"),
    "master_games": ("master_games", "slug"),
    "sparring_tabiyas": ("sparring_tabiyas", "slug"),
    "evaluation_drills": ("evaluation_drills", "slug"),
}
JSON_FIELDS = {
    "line_uci",
    "themes",
    "best_moves_uci",
    "candidates_json",
    "trap_explanations_json",
    "defense_moves_uci",
    "stops_json",
    "stop_rules_json",
    "factors_json",
}


def _values(item):
    result = {}
    for key, value in item.items():
        if key in JSON_FIELDS and not isinstance(value, str):
            value = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        result[key] = value
    if "pgn" in item:
        from app.services.master_games import validate_seed

        validate_seed(item)
        return result
    board = chess.Board(item["fen"])
    if not board.is_valid():
        raise ValueError(f"Некорректный FEN в сиде: {item.get('slug') or item.get('external_id')}")
    return result


def load_pack(conn, name, payload):
    table, unique = PACKS[name]
    version = int(payload["version"])
    current = conn.execute(
        "SELECT version FROM content_packs WHERE name=?", (name,)
    ).fetchone()
    if current and current[0] == version:
        return {"pack": name, "version": version, "items": 0, "unchanged": True}
    if current and current[0] > version:
        raise ValueError(f"Пакет {name} устарел")
    items = payload["items"]
    for raw in items:
        item = _values(raw)
        if table == "lib_puzzles":
            missing = set(PUZZLE_FIELDS) - item.keys()
            if missing:
                raise ValueError(f"В задаче нет полей: {', '.join(sorted(missing))}")
        columns = list(item)
        assignments = ",".join(f"{key}=excluded.{key}" for key in columns if key != unique)
        sql = (
            f"INSERT INTO {table}({','.join(columns)}) VALUES({','.join('?' for _ in columns)}) "
            f"ON CONFLICT({unique}) DO UPDATE SET {assignments}"
        )
        conn.execute(sql, tuple(item.values()))
        if table == "lib_puzzles":
            row = conn.execute(
                "SELECT id FROM lib_puzzles WHERE external_id=?", (item["external_id"],)
            ).fetchone()
            conn.execute("DELETE FROM lib_puzzle_themes WHERE puzzle_id=?", (row[0],))
            conn.executemany(
                "INSERT INTO lib_puzzle_themes(puzzle_id,theme) VALUES(?,?)",
                [(row[0], theme) for theme in raw["themes"]],
            )
    conn.execute(
        """INSERT INTO content_packs(name,version,loaded) VALUES(?,?,CURRENT_TIMESTAMP)
        ON CONFLICT(name) DO UPDATE SET version=excluded.version,loaded=CURRENT_TIMESTAMP""",
        (name, version),
    )
    return {"pack": name, "version": version, "items": len(items), "unchanged": False}


def load_all(conn, seed_dir=None):
    results = []
    directory = Path(seed_dir) if seed_dir else SEED_DIR
    for name in PACKS:
        path = directory / f"{name}.json"
        if not path.exists():
            continue
        payload = json.loads(path.read_text("utf-8"))
        results.append(load_pack(conn, name, payload))
    return results
