import json
import os
import shutil

import chess
import pytest
from conftest import PGN


def events(response):
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


def test_missing_engine(client):
    settings = client.get("/api/settings").json()
    client.put("/api/settings", json={**settings, "engine_path": "/missing/stockfish"})
    assert events(client.get("/api/engine/live", params={"fen": chess.STARTING_FEN}))[0]["error"]
    client.post("/api/games/import", json={"pgn": PGN})
    client.post("/api/engine/jobs", json={"ids": [1]})
    assert events(client.get("/api/engine/jobs/1/events"))[-1]["status"] == "failed"


def test_native_stockfish(client):
    path = os.getenv("STOCKFISH_PATH") or shutil.which("stockfish")
    if not path:
        pytest.skip("Задайте STOCKFISH_PATH для интеграционного теста UCI")
    config = client.get("/api/settings").json()
    client.put(
        "/api/settings",
        json={**config, "engine_path": path, "quick_depth": 5, "deep_depth": 8, "username": "Student"},
    )
    stream = events(client.get("/api/engine/live", params={"fen": chess.STARTING_FEN, "depth": 5}))
    assert stream[-1]["end"] and stream[-2]["pv"]
    client.post("/api/games/import", json={"pgn": PGN})
    client.post("/api/engine/jobs", json={"ids": [1]})
    job = events(client.get("/api/engine/jobs/1/events"))[-1]
    assert job["status"] == "complete" and job["done"] == 1
    telemetry = job["telemetry"]
    assert telemetry["settings"]["quick_depth"] == 5
    assert telemetry["settings"]["quick_multipv"] == 1
    assert telemetry["saved_plies"] == telemetry["total_plies"] == 4
    assert telemetry["workers"][0]["engine"]["threads"] == 1
    assert telemetry["workers"][0]["phase"] == "finished"
    game = client.get("/api/games/1").json()
    assert game["reviewed"] and game["moves"][-1]["mate"] == 0
    report = client.get("/api/analytics?min_moves=0").json()
    assert report["moves"] == 2 and report["accuracy"] < 100
    assert client.post("/api/puzzles/personal").json()["added"] >= 1
    assert client.get("/api/puzzles/next?source=personal").json() is None
    assert client.get("/api/puzzles/next?source=personal&ignore_quarantine=true").json()["game_id"] == 1
