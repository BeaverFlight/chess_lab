import os

import chess
import pytest
from app.db.database import db
from app.services.sparring import GYM
from conftest import PGN


def test_notes_and_woodpecker(client):
    client.post("/api/games/import", json={"pgn": PGN})
    assert (
        client.patch(
            "/api/games/1/moves/1/note",
            json={"user_comment": "Забыл угрозу", "psych_tags": ["Автопилот"]},
        ).status_code
        == 200
    )
    assert client.get("/api/games/1").json()["moves"][0]["psych_tags"] == ["Автопилот"]
    csv = f"PuzzleId,FEN,Moves,Rating,Themes\na,{chess.STARTING_FEN},e2e4 e7e5,1000,opening\n"
    client.post("/api/puzzles/import", content=csv)
    assert client.get("/api/puzzles/next?min_rating=1200").json() is None
    sid = client.post(
        "/api/puzzles/sets", json={"name": "Дебюты", "count": 1, "theme": "opening"}
    ).json()["id"]
    p = client.get(f"/api/puzzles/next?set_id={sid}").json()
    body = {"moves": ["e7e5"], "set_id": sid, "round": 1}
    assert client.post(f"/api/puzzles/{p['id']}/attempt", json=body).json()["finished"]
    assert client.post(f"/api/puzzles/{p['id']}/attempt", json=body).status_code == 400
    assert client.get("/api/puzzles/sets").json()[0]["round"] == 2


def test_gym_goal_and_retry(client):
    assert len(client.get("/api/sparring").json()) == len(GYM)
    for _, fen, *_ in GYM:
        assert chess.Board(fen).is_valid()
    with db() as conn:
        conn.execute(
            "UPDATE sparring_positions SET fen='7k/5Q2/6K1/8/8/8/8/8 w - - 0 1',side='white',goal='mate' WHERE id=1"
        )
    run = client.post("/api/sparring/1/start").json()
    body = {"run_id": run["run_id"], "ply": 0, "move": "f7g7"}
    assert client.post("/api/sparring/1/move", json=body).json()["status"] == "won"
    assert client.post("/api/sparring/1/move", json=body).status_code == 400
    assert next(p for p in client.get("/api/sparring").json() if p["id"] == 1)["wins"] == 1


def test_bot_reply(client):
    if not os.getenv("STOCKFISH_PATH"):
        pytest.skip("Нужен Stockfish")
    config = client.get("/api/settings").json()
    client.put("/api/settings", json={**config, "engine_path": os.environ["STOCKFISH_PATH"]})
    run = client.post("/api/sparring/1/start").json()
    res = client.post(
        "/api/sparring/1/move", json={"run_id": run["run_id"], "ply": 0, "move": "b2b3"}
    ).json()
    assert res["reply"] and res["effective_elo"] and res["ply"] == 2
