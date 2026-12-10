import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CHESSLAB_DATA", str(tmp_path))
    with TestClient(app, base_url="http://127.0.0.1:8765") as test:
        yield test


PGN = """[Event "Учебная"]
[Date "2025.01.10"]
[UTCTime "12:00:00"]
[White "Student"]
[Black "Coach"]
[TimeControl "600+5"]
[Result "0-1"]

1. f3 {[%clk 0:09:58]} e5 {[%clk 0:09:55]} 2. g4 Qh4# 0-1"""
