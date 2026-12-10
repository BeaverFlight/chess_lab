import json
import os
import shutil
from collections import Counter

import chess
import pytest

from app.db.database import db, one
from app.services import master_games
from app.config import settings, save_settings


def test_master_scoring_retry_completion_and_export(client, monkeypatch):
    catalog = client.get("/api/master-games").json()
    key = catalog[0]["id"]
    run = client.post(f"/api/master-games/{key}/start").json()
    game, stops, _ = master_games.lesson(key)
    url = f"/api/master-games/runs/{run['run']}/guess"

    async def compare(board, move):
        board = board.copy()
        board.push(move)
        return loss, [move.uci(), next(iter(board.legal_moves)).uci()], "Линия"

    monkeypatch.setattr(master_games, "compare", compare)
    for i, s in enumerate(stops):
        board = chess.Board(run["positions"][s["ply"]]["fen"])
        other = next(
            m.uci() for m in board.legal_moves if m.uci() not in s["accepted_moves"]
        )
        if i == 0:
            loss = 31
            ans = client.post(url, json={"ply": s["ply"], "move": other}).json()
            assert ans["points"] == 0 and not ans["advance"] and ans["master"] == ""
            loss = 30
            ans = client.post(url, json={"ply": s["ply"], "move": other}).json()
            assert ans["advance"] and ans["points"] == 2 and ans["master"]
        else:
            ans = client.post(
                url, json={"ply": s["ply"], "move": s["accepted_moves"][0]}
            ).json()
            assert ans["advance"] and ans["points"] == 3
    assert ans["finished"] and ans["score"] == len(stops) * 3 - 1
    assert client.post(url, json={"ply": s["ply"], "move": other}).status_code == 400
    progress = one("SELECT * FROM library_progress WHERE item_type='master'")
    assert progress["attempts"] == 1 and progress["best_score"] == ans["score"]
    for target in ("puzzle", "repertoire"):
        assert client.post(
            f"/api/master-games/{key}/collect?ply={s['ply']}&target={target}"
        ).json()["id"]
    assert "chesslab_patch_v2" in client.get(f"/api/coach/context/master/{key}").text


def test_ai_lesson_in_catalog_and_undo(client):
    action = dict(
        type="create_master_lesson",
        title="Учебный пример",
        collection="Мой ИИ",
        side="white",
        white="Белые",
        black="Чёрные",
        pgn="1. e4 e5 *",
        stops=[
            dict(
                ply=0,
                question="Как занять центр?",
                accepted_moves=["d4"],
                explanation="Две возможности.",
            )
        ],
    )
    text = json.dumps(
        dict(
            schema_version="chesslab_patch_v2",
            title="Урок",
            summary_md="Разбор",
            actions=[action],
        )
    )
    result = client.post(
        "/api/coach/patch/apply", json={"text": text, "selected": [0]}
    ).json()
    key = next(
        g["id"]
        for g in client.get("/api/master-games").json()
        if g["collection"] == "Уроки от ИИ"
    )
    run = client.post(f"/api/master-games/{key}/start").json()
    assert (
        client.post(
            f"/api/master-games/runs/{run['run']}/guess",
            json={"ply": 0, "move": "d2d4"},
        ).json()["points"]
        == 3
    )
    client.post(f"/api/coach/patch/{result['id']}/undo").raise_for_status()
    assert key not in [g["id"] for g in client.get("/api/master-games").json()]


def test_daily_plan_is_stable_and_graded_once(client):
    url = "/api/training/daily-playlist"
    plan = client.get(url).json()
    assert plan == client.get(url).json()
    assert plan["total"] == 15 and plan["completed"] == 0
    assert Counter(i["kind"] for i in plan["items"]) == dict(
        blunder=2, puzzle=5, exchange=1, prophylaxis=1, endgame=1, repertoire=5
    )
    for card in plan["items"]:
        if card["kind"] == "repertoire":
            key = card["id"]
            move = json.loads(
                one("SELECT moves FROM repertoire_cards WHERE id=?", (key,))["moves"]
            )[0]
            for _ in range(2):
                assert client.post(
                    f"/api/training/repertoire/{key}?move={move}"
                ).json()["correct"]
            break
    assert client.get(url).json()["completed"] == 1
    assert len(client.get("/api/training/skills").json()["branches"]) == 5
    drill = client.get("/api/training/prophylaxis").json()[0]
    assert (
        client.post(
            f"/api/training/prophylaxis/{drill['id']}/attempt",
            json={"step": 2, "move": "e2e4"},
        ).status_code
        == 400
    )


def test_arena_native_bot_save_and_analyse(client):
    path = os.getenv("STOCKFISH_PATH") or shutil.which("stockfish")
    if not path:
        pytest.skip("Укажите STOCKFISH_PATH для проверки UCI")
    cfg = settings().model_copy(
        update={
            "engine_path": path,
            "sparring_engine_path": path,
            "quick_depth": 2,
            "deep_depth": 4,
        }
    )
    save_settings(cfg)
    templates = client.get("/api/training/tabiyas").json()
    key = client.post(
        f"/api/training/tabiyas/{templates[0]['id']}/prepare?elo=1000"
    ).json()["id"]
    with db() as conn:
        assert (
            conn.execute(
                "SELECT move_limit FROM sparring_positions WHERE id=?", (key,)
            ).fetchone()[0]
            == 18
        )
        conn.execute("UPDATE sparring_positions SET move_limit=1 WHERE id=?", (key,))
    run = client.post(f"/api/sparring/{key}/start").json()
    board = chess.Board(run["fen"])
    move = next(iter(board.legal_moves))
    outcome = client.post(
        f"/api/sparring/{key}/move",
        json=dict(run_id=run["run_id"], ply=run["ply"], move=move.uci()),
    ).json()
    assert outcome["status"] == "finished" and outcome["effective_elo"] >= 1000
    url = f"/api/sparring/runs/{run['run_id']}/save"
    gid = client.post(url).json()["id"]
    assert client.post(url).json() == {"id": gid}
    assert one(
        "SELECT start_fen,result,ply_count FROM games WHERE id=?", (gid,)
    ) == dict(start_fen=run["fen"], result="*", ply_count=2)
    import asyncio

    loss, pv, san = asyncio.run(master_games.compare(board, move))
    assert loss >= 0 and pv[0] == move.uci() and san


def test_daily_streak_and_personal_repertoire(client):
    from datetime import date, timedelta

    with db() as conn:
        for delta in (1, 2, 4):
            conn.execute(
                "INSERT INTO daily_sessions(session_date,playlist_json,total,completed) VALUES(?,'[]',1,1)",
                ((date.today() - timedelta(days=delta)).isoformat(),),
            )
        conn.execute("""INSERT INTO studies(title,kind,side,pgn)
            VALUES('Шотландская','repertoire','white','1. e4 e5 2. Nf3 Nc6 3. d4 *')""")
    day = client.get("/api/training/daily-playlist").json()
    assert day["streak"] == 2
    cards = [i for i in day["items"] if i["kind"] == "repertoire"]
    assert len(cards) == 3 and all(not i["starter"] for i in cards)
    with db() as conn:
        conn.execute(
            "UPDATE daily_sessions SET completed=total WHERE session_date=?",
            (date.today().isoformat(),),
        )
    assert client.get("/api/training/daily-playlist").json()["streak"] == 3


def test_endgame_engine_failure_allows_same_move_retry(client, monkeypatch):
    from app.services import endgames

    lesson = next(i for i in endgames.lessons() if i["goal"] == "mate")
    run = client.post(f"/api/training/endgames/{lesson['id']}/start").json()
    move = next(
        m
        for m in chess.Board(run["fen"]).legal_moves
        if not chess.Board(run["fen"]).gives_check(m)
    )

    async def fail(*args):
        raise ValueError("Ошибка движка")

    monkeypatch.setattr(endgames, "bot", fail)
    url = f"/api/training/endgames/{lesson['id']}/move"
    body = {"run_id": run["run_id"], "ply": run["ply"], "move": move.uci()}
    for _ in range(2):
        assert client.post(url, json=body).json()["detail"] == "Ошибка движка"
