import io
import json
import threading

import chess
import zstandard

from app.db.database import db, library_db, migrate
from app.services import lichess_loader


CSV = """PuzzleId,FEN,Moves,Rating,Themes
p1,rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1,e2e4 e7e5,1000,fork
p2,rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1,d2d4 d7d5,1200,fork
"""


class CompressedResponse:
    def __init__(self, text=CSV):
        self.data = io.BytesIO(zstandard.ZstdCompressor().compress(text.encode()))

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def raise_for_status(self):
        return None

    def iter_raw(self):
        while chunk := self.data.read(17):
            yield chunk


def test_streaming_zstd_import_and_cancel(tmp_path, monkeypatch):
    monkeypatch.setenv("CHESSLAB_DATA", str(tmp_path))
    migrate()
    params = {"min_rating": 800, "max_rating": 2000, "limit": 2, "themes": ["fork"]}
    job_id = lichess_loader.create_job(params)
    result = lichess_loader.run_download(
        job_id, params, stream_factory=lambda *args, **kwargs: CompressedResponse()
    )
    assert result["status"] == "complete"
    assert result["inserted"] == 2 and result["theme_counts"] == {"fork": 2}
    with library_db() as conn:
        row = conn.execute("SELECT * FROM lib_puzzles WHERE external_id='lichess:p1'").fetchone()
        board = chess.Board(row["fen"])
        assert board.turn == chess.BLACK and board.piece_at(chess.E4).symbol() == "P"
        assert conn.execute("SELECT COUNT(*) FROM lib_puzzle_themes WHERE puzzle_id=?", (row["id"],)).fetchone()[0] == 1
    cancel_id = lichess_loader.create_job({**params, "limit": 1})
    event = threading.Event()
    event.set()
    cancelled = lichess_loader.run_download(
        cancel_id,
        {**params, "limit": 1},
        cancel_event=event,
        stream_factory=lambda *args, **kwargs: CompressedResponse(),
    )
    assert cancelled["status"] == "cancelled" and cancelled["processed"] == 0


def test_seed_loader_idempotent(client):
    with library_db() as conn:
        before = conn.execute("SELECT COUNT(*) FROM lib_puzzles").fetchone()[0]
        packs = conn.execute("SELECT COUNT(*) FROM content_packs").fetchone()[0]
    migrate()
    with library_db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM lib_puzzles").fetchone()[0] == before == 300
        assert conn.execute("SELECT COUNT(*) FROM content_packs").fetchone()[0] == packs


def test_library_puzzle_and_woodpecker(client):
    puzzle = client.get("/api/training/puzzles/next?source=starter&themes=fork").json()
    assert puzzle["id"].startswith("lib:") and "fork" in puzzle["themes"]
    numeric_id = int(puzzle["id"].split(":")[1])
    with library_db() as conn:
        line = json.loads(conn.execute("SELECT line_uci FROM lib_puzzles WHERE id=?", (numeric_id,)).fetchone()[0])
    answer = client.post(f"/api/training/puzzles/{puzzle['id']}/attempt", json={"moves": line if len(line) % 2 else line[:-1]}).json()
    assert answer["correct"] and answer["finished"]
    with db() as conn:
        assert conn.execute("SELECT attempts FROM library_progress WHERE item_type='puzzle' AND item_id=?", (numeric_id,)).fetchone()[0] == 1
    created = client.post(
        "/api/training/woodpecker/sets",
        json={"name": "30 точных", "size": 30, "themes": [], "min_rating": 900, "max_rating": 1750, "personal_percent": 0},
    ).json()
    current = client.get(f"/api/training/puzzles/next?set_id={created['id']}").json()
    assert current["size"] == 30 and current["round"] == 1
    with library_db() as conn:
        line = json.loads(conn.execute("SELECT line_uci FROM lib_puzzles WHERE id=?", (int(current["id"].split(":")[1]),)).fetchone()[0])
    answer = client.post(
        f"/api/training/puzzles/{current['id']}/attempt",
        json={"moves": [line[0]], "set_id": created["id"], "round": 1},
    ).json()
    assert answer["correct"]


def test_woodpecker_complete_round_statistics(client):
    created = client.post(
        "/api/training/woodpecker/sets",
        json={"name": "Полный круг", "size": 30, "themes": [], "min_rating": 900, "max_rating": 1750, "personal_percent": 0},
    ).json()
    for position in range(30):
        current = client.get(f"/api/training/puzzles/next?set_id={created['id']}").json()
        assert current["cursor"] == position and current["round"] == 1
        numeric_id = int(current["id"].split(":")[1])
        with library_db() as conn:
            line = json.loads(conn.execute("SELECT line_uci FROM lib_puzzles WHERE id=?", (numeric_id,)).fetchone()[0])
        answer = client.post(
            f"/api/training/puzzles/{current['id']}/attempt",
            json={"moves": line if len(line) % 2 else line[:-1], "set_id": created["id"], "round": 1},
        )
        assert answer.is_success, answer.text
        assert answer.json()["correct"] and answer.json()["finished"]
        if position < 29:
            assert "run" not in answer.json()
    assert answer.json()["run"]["accuracy"] == 100
    runs = client.get(f"/api/training/woodpecker/sets/{created['id']}/runs").json()
    assert len(runs) == 1
    assert runs[0]["round"] == 1 and runs[0]["correct"] == 30 and runs[0]["attempts"] == 30
    assert runs[0]["accuracy"] == 100 and runs[0]["seconds"] >= 0 and runs[0]["finished"]
    current = next(item for item in client.get("/api/training/woodpecker/sets").json() if item["id"] == created["id"])
    assert current["round"] == 2 and current["cursor"] == 0
    assert current["last_seconds"] == runs[0]["seconds"]
    second_round = client.get(f"/api/training/puzzles/next?set_id={created['id']}").json()
    assert second_round["round"] == 2 and second_round["cursor"] == 0


def test_specialised_drills_and_two_step_prophylaxis(client):
    assert len(client.get("/api/training/endgames").json()) == 32
    exchange = client.get("/api/training/exchanges").json()[0]
    with library_db() as conn:
        row = conn.execute("SELECT * FROM exchange_drills WHERE id=?", (exchange["id"],)).fetchone()
        best = json.loads(row["best_moves_uci"])[0]
    result = client.post(
        f"/api/training/exchanges/{exchange['id']}/attempt",
        json={"exchange": bool(row["should_exchange"]), "move": best},
    ).json()
    assert result["correct"] and result["decision_correct"] and result["move_correct"]
    blunder = client.get("/api/training/blunders").json()[0]
    with library_db() as conn:
        safe = conn.execute("SELECT safe_move_uci FROM blunder_drills WHERE id=?", (blunder["id"],)).fetchone()[0]
    assert client.post(f"/api/training/blunders/{blunder['id']}/attempt", json={"move": safe}).json()["correct"]
    drill = client.get("/api/training/prophylaxis").json()[0]
    with library_db() as conn:
        row = conn.execute("SELECT * FROM prophylaxis_drills WHERE id=?", (drill["id"],)).fetchone()
        defense = json.loads(row["defense_moves_uci"])[0]
    wrong = client.post(f"/api/training/prophylaxis/{drill['id']}/attempt", json={"step": 1, "move": defense}).json()
    assert not wrong["correct"] and wrong["threat_uci"] is None
    first = client.post(f"/api/training/prophylaxis/{drill['id']}/attempt", json={"step": 1, "move": row["threat_uci"]}).json()
    assert first["correct"] and first["step"] == 2 and first["threat_san"]
    second = client.post(f"/api/training/prophylaxis/{drill['id']}/attempt", json={"step": 2, "move": defense}).json()
    assert second["correct"] and second["step"] == 3
    assert second["threat_uci"] == row["threat_uci"]
    assert second["threat_san"] == row["threat_san"]
    assert second["threat_explanation"] == row["threat_explanation"]


def test_personal_drill_generation_is_idempotent(client):
    from conftest import PGN

    client.post("/api/games/import", json={"pgn": PGN}).raise_for_status()
    fen = "rnbqkbnr/ppp1pppp/8/3p4/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2"
    with db() as conn:
        conn.execute(
            """INSERT INTO moves(game_id,ply,side,san,uci,fen,piece,phase)
            VALUES(1,99,'white','exd5','e4d5',?,'p','Дебют')""",
            (fen,),
        )
        conn.execute(
            """INSERT INTO reviews
            (game_id,ply,best,pv,loss,accuracy,label,motifs,cpl_loss,is_bad_exchange,allowed_motifs,refutation_pv)
            VALUES(1,99,'c2c3','c2c3',1.2,40,'Ошибка','[]',120,1,?,?)""",
            (json.dumps(["Угроза после своей атаки"], ensure_ascii=False), json.dumps(["e7e5"])),
        )
    first = client.post("/api/training/personal/generate")
    assert first.is_success, first.text
    assert first.json() == {"exchange": 1, "blunder": 1, "prophylaxis": 1}
    assert client.post("/api/training/personal/generate").json() == {
        "exchange": 0,
        "blunder": 0,
        "prophylaxis": 0,
    }
    for path in ("exchanges", "blunders", "prophylaxis"):
        cards = client.get(f"/api/training/{path}").json()
        assert any(card["source"] == "personal" for card in cards)


def test_calculation_and_vision_score(client):
    puzzle = client.get("/api/training/vision/calculation").json()
    with library_db() as conn:
        line = json.loads(
            conn.execute(
                "SELECT line_uci FROM lib_puzzles WHERE id=?", (int(puzzle["id"].split(":")[1]),)
            ).fetchone()[0]
        )
    result = client.post(
        f"/api/training/vision/calculation/{puzzle['id'].split(':')[1]}/attempt",
        json={"moves": line},
    )
    assert result.is_success and result.json()["correct"]
    saved = client.post(
        "/api/training/vision/scores",
        json={"mode": "coordinates", "score": 24, "accuracy": 92.5, "duration": 60},
    )
    assert saved.is_success and saved.json()["saved"]
    scores = client.get("/api/training/vision/scores?mode=coordinates").json()
    assert scores[0]["score"] == 24 and scores[0]["accuracy"] == 92.5


def test_endgame_move_requires_valid_body(client):
    lesson_id = client.get("/api/training/endgames").json()[0]["id"]
    assert client.post(
        f"/api/training/endgames/{lesson_id}/move",
        json={"run_id": "missing", "ply": -1, "move": "e2e4"},
    ).status_code == 422


def test_migrate_phase_a_library(tmp_path,monkeypatch):
    import sqlite3
    monkeypatch.setenv("CHESSLAB_DATA",str(tmp_path))
    with sqlite3.connect(tmp_path/"library.sqlite3") as conn:
        conn.execute("CREATE TABLE content_packs(name TEXT PRIMARY KEY,version INTEGER NOT NULL)")
        conn.execute("PRAGMA user_version=1")
    migrate()
    migrate()
    with library_db() as conn:
        assert conn.execute("SELECT count(*) FROM lib_puzzles").fetchone()[0]==300
