"""Memory-bounded Lichess puzzle download with durable checkpoints."""

import csv
import io
import json
import threading
from datetime import datetime, timezone
from uuid import uuid4

import chess
import httpx
import zstandard

from app.db.database import library_db

URL = "https://database.lichess.org/lichess_db_puzzle.csv.zst"
THEMES = [
    "hangingPiece",
    "defensiveMove",
    "quietMove",
    "discoveredAttack",
    "fork",
    "pin",
    "backRankMate",
    "mateIn2",
    "mateIn3",
    "endgame",
    "capturingDefender",
    "intermezzo",
]
ACTIVE = {}
BATCH_SIZE = 5000


def now():
    return datetime.now(timezone.utc).isoformat()


def create_job(params):
    job_id = uuid4().hex
    with library_db() as conn:
        running = conn.execute(
            "SELECT id FROM lichess_downloads WHERE status IN ('pending','running','cancelling')"
        ).fetchone()
        if running:
            raise ValueError("Загрузка уже выполняется")
        conn.execute(
            "INSERT INTO lichess_downloads(id,status,params_json) VALUES(?,'pending',?)",
            (job_id, json.dumps(params, separators=(",", ":"))),
        )
    return job_id


def job(job_id=None):
    with library_db() as conn:
        row = (
            conn.execute("SELECT * FROM lichess_downloads WHERE id=?", (job_id,)).fetchone()
            if job_id
            else conn.execute("SELECT * FROM lichess_downloads ORDER BY created DESC LIMIT 1").fetchone()
        )
    if not row:
        return None
    result = dict(row)
    result["params"] = json.loads(result.pop("params_json"))
    result["theme_counts"] = json.loads(result.pop("theme_counts_json"))
    return result


def _checkpoint(job_id, status, processed, inserted, skipped, counts, error=""):
    with library_db() as conn:
        conn.execute(
            """UPDATE lichess_downloads SET status=?,processed=?,inserted=?,skipped=?,
            theme_counts_json=?,error=?,updated=CURRENT_TIMESTAMP WHERE id=?""",
            (status, processed, inserted, skipped, json.dumps(counts), error, job_id),
        )


def cancel(job_id):
    job_row = job(job_id)
    if not job_row:
        raise KeyError("Загрузка не найдена")
    event = ACTIVE.get(job_id)
    if event:
        event.set()
    with library_db() as conn:
        conn.execute(
            "UPDATE lichess_downloads SET status='cancelling',updated=CURRENT_TIMESTAMP WHERE id=? AND status IN ('pending','running')",
            (job_id,),
        )
    return {"id": job_id, "status": "cancelling"}


class ResponseStream(io.RawIOBase):
    """Adapter: httpx.Response.read() has no size argument."""

    def __init__(self, response):
        self.iterator = response.iter_raw()
        self.buffer = bytearray()

    def readable(self):
        return True

    def read(self, size=-1):
        if size is None or size < 0:
            size = 65536
        while len(self.buffer) < size:
            try:
                self.buffer.extend(next(self.iterator))
            except StopIteration:
                break
        result = bytes(self.buffer[:size])
        del self.buffer[:size]
        return result


def _flush(job_id, batch, counts, processed, inserted, skipped, status="running"):
    if not batch:
        _checkpoint(job_id, status, processed, inserted, skipped, counts)
        return 0
    added = 0
    with library_db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        for item in batch:
            result = conn.execute(
                """INSERT OR IGNORE INTO lib_puzzles
                (external_id,fen,line_uci,themes,rating,source,prompt,explanation)
                VALUES(?,?,?,?,?,'lichess','Найдите лучший ход.','Импортированная задача Lichess.')""",
                item,
            )
            added += result.rowcount
            row = conn.execute(
                "SELECT id FROM lib_puzzles WHERE external_id=?", (item[0],)
            ).fetchone()
            themes = json.loads(item[3])
            conn.executemany(
                "INSERT OR IGNORE INTO lib_puzzle_themes(puzzle_id,theme) VALUES(?,?)",
                [(row[0], theme) for theme in themes],
            )
        conn.execute(
            """UPDATE lichess_downloads SET status=?,processed=?,inserted=inserted+?,skipped=?,
            theme_counts_json=?,updated=CURRENT_TIMESTAMP WHERE id=?""",
            (status, processed, added, skipped, json.dumps(counts), job_id),
        )
    batch.clear()
    return added


def run_download(
    job_id,
    params,
    cancel_event=None,
    stream_factory=None,
):
    """Run synchronously; the API moves this function to a worker thread."""
    cancel_event = cancel_event or threading.Event()
    ACTIVE[job_id] = cancel_event
    stream_factory = stream_factory or httpx.stream
    min_rating = int(params.get("min_rating", 800))
    max_rating = int(params.get("max_rating", 2000))
    limit = int(params.get("limit", 60000))
    selected = [t for t in params.get("themes", THEMES) if t in THEMES] or THEMES
    quota = (limit + len(selected) - 1) // len(selected)
    counts = {theme: 0 for theme in selected}
    processed = inserted = skipped = 0
    batch = []
    status = "complete"
    try:
        _checkpoint(job_id, "running", 0, 0, 0, counts)
        with stream_factory("GET", URL, follow_redirects=True, timeout=60) as response:
            response.raise_for_status()
            decompressor = zstandard.ZstdDecompressor(max_window_size=2**27)
            with decompressor.stream_reader(
                ResponseStream(response), read_across_frames=True
            ) as raw, io.TextIOWrapper(raw, encoding="utf-8-sig", newline="") as text:
                reader = csv.DictReader(text)
                required = {"PuzzleId", "FEN", "Moves", "Rating", "Themes"}
                if not required.issubset(reader.fieldnames or []):
                    raise ValueError("В ответе нет колонок базы задач Lichess")
                for row in reader:
                    if cancel_event.is_set():
                        status = "cancelled"
                        break
                    processed += 1
                    try:
                        rating = int(row["Rating"])
                        if not min_rating <= rating <= max_rating:
                            continue
                        row_themes = row["Themes"].split()
                        available = [
                            theme
                            for theme in selected
                            if theme in row_themes and counts[theme] < quota
                        ]
                        if not available:
                            continue
                        primary = min(available, key=lambda theme: counts[theme])
                        moves = row["Moves"].split()
                        if len(moves) < 2:
                            raise ValueError("Пустое решение")
                        board = chess.Board(row["FEN"])
                        board.push_uci(moves[0])
                        for uci in moves[1:]:
                            board.push_uci(uci)
                        position = chess.Board(row["FEN"])
                        position.push_uci(moves[0])
                        batch.append(
                            (
                                "lichess:" + row["PuzzleId"],
                                position.fen(),
                                json.dumps(moves[1:], separators=(",", ":")),
                                json.dumps(row_themes, separators=(",", ":")),
                                rating,
                            )
                        )
                        counts[primary] += 1
                    except (ValueError, TypeError, KeyError, AttributeError):
                        skipped += 1
                        continue
                    if len(batch) >= BATCH_SIZE:
                        inserted += _flush(
                            job_id, batch, counts, processed, inserted, skipped
                        )
                    elif processed % 1000 == 0:
                        _checkpoint(job_id, "running", processed, inserted, skipped, counts)
                    if sum(counts.values()) >= limit or all(
                        counts[theme] >= quota for theme in selected
                    ):
                        break
        inserted += _flush(job_id, batch, counts, processed, inserted, skipped, status)
    except Exception as exc:
        status = "failed"
        _checkpoint(job_id, status, processed, inserted, skipped, counts, str(exc))
        raise
    finally:
        ACTIVE.pop(job_id, None)
    return job(job_id)
