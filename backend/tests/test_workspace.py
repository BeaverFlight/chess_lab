import chess
from app.db.database import db
from app.engine.evaluator import metrics
from app.engine.motif_detector import detect
from conftest import PGN


def test_import_clocks_dedup_and_settings(client):
    assert client.post("/api/games/import", json={"pgn": PGN}).json()["added"] == 1
    assert client.post("/api/games/import", json={"pgn": PGN}).json()["duplicates"] == 1
    game = client.get("/api/games/1").json()
    assert [m["san"] for m in game["moves"]] == ["f3", "e5", "g4", "Qh4#"]
    assert game["moves"][0]["spent"] == 7
    assert game["moves"][2]["spent"] is None
    assert len(client.get("/api/games?q=coach&category=Рапид").json()) == 1
    config = client.get("/api/settings").json()
    assert client.put("/api/settings", json={**config, "username": "student"}).status_code == 200
    assert client.get("/api/analytics?min_moves=0").json()["results"] == {"Поражение": 1}
    assert client.put("/api/settings", json={**config, "deep_depth": 2}).status_code == 400


def test_import_rollback(client):
    response = client.post("/api/games/import", json={"pgn": PGN + '\n\n[Event "Broken"]\n\n*'})
    assert response.status_code == 400
    assert client.get("/api/games").json() == []


def test_repertoire_variations_and_radar(client):
    client.post("/api/games/import", json={"pgn": PGN})
    config = client.get("/api/settings").json()
    client.put("/api/settings", json={**config, "username": "student"})
    body = {"title": "Белыми", "kind": "repertoire", "side": "white", "pgn": "1. e4 (1. d4 d5) e5 *"}
    chapter = client.post("/api/studies", json=body).json()
    assert len(chapter["tree"]["children"]) == 2
    deviation = client.get("/api/repertoire/deviations").json()[0]
    assert deviation["san"] == "f3" and deviation["expected"] == ["d4", "e4"]
    edited = {
        "uci": "",
        "comment": "Идея",
        "children": [{"uci": "c2c4", "comment": "Английское начало", "children": []}],
    }
    response = client.put("/api/studies/1", json={**body, "tree": edited})
    assert len(response.json()["tree"]["children"]) == 3
    assert "Английское начало" in client.post("/api/studies/export", json={**body, "tree": edited}).text
    edited["children"][0]["uci"] = "c2c7"
    assert client.put("/api/studies/1", json={**body, "tree": edited}).status_code == 400


def test_puzzle_turn_line_and_fsrs(client):
    csv = (
        "PuzzleId,FEN,Moves,Rating,Themes\na,"
        + chess.STARTING_FEN
        + ",e2e4 e7e5 g1f3 b8c6,1000,opening\n"
    )
    assert client.post("/api/puzzles/import", content=csv).json()["added"] == 1
    assert client.post("/api/puzzles/import", content=csv).json()["duplicates"] == 1
    puzzle = client.get("/api/puzzles/next").json()
    assert chess.Board(puzzle["fen"]).turn == chess.BLACK
    attempt = "/api/puzzles/1/attempt"
    first = client.post(attempt, json={"moves": ["e7e5"]}).json()
    assert first["reply"] == "g1f3" and not first["finished"]
    moves = {"moves": ["e7e5", "g1f3", "b8c6"]}
    assert client.post(attempt, json=moves).json()["due"]
    assert client.post(attempt, json=moves).status_code == 400
    assert client.get("/api/puzzles/next").json() is None


def test_coach_roundtrip(client):
    plan = {
        "schema_version": "coach_prescription_v1",
        "summary": "План",
        "tasks": [{"title": "Центр", "instruction": "Найдите ход", "fen": chess.STARTING_FEN}],
    }
    assert "coach_prescription_v1" in client.get("/api/coach/dossier").text
    for _ in range(2):
        assert client.post("/api/coach/plans", json=plan).status_code == 200
    assert len(client.get("/api/coach/plans").json()) == 1
    plan["tasks"][0]["fen"] = "bad"
    assert client.post("/api/coach/plans", json=plan).status_code == 422


def test_metrics_motifs_and_db(client):
    assert metrics(500, -500, True)[2] == "Зевок"
    assert metrics(500, -500, False)[1] == 100
    board = chess.Board()
    for move in ("f3", "e5", "g4"):
        board.push_san(move)
    assert "Мат" in detect(board, board.parse_san("Qh4#"))
    with db() as conn:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"


def test_local_origin(client):
    assert (
        client.post(
            "/api/games/import", json={"pgn": PGN}, headers={"Origin": "https://unrelated.example"}
        ).status_code
        == 403
    )


def test_annotated_book(client):
    book = {
        "title": "Дебюты",
        "pgn": '[Event "Глава A"]\n\n1. e4 {Центр} *\n\n[Event "Глава Б"]\n\n1. d4 (1. Nf3) *',
    }
    assert client.post("/api/studies/book", json=book).json() == {"chapters": 2}
    assert {c["book"] for c in client.get("/api/studies").json()} == {"Дебюты"}
    assert len(client.get("/api/studies/2").json()["tree"]["children"]) == 2
