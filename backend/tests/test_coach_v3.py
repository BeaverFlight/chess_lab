import chess
from conftest import PGN


def document():
    return dict(
        schema_version="coach_prescription_v1",
        summary="Работа над центром",
        weekly_focus=dict(
            title="Центр", rules_before_move=["Проверь угрозы"], recommended_themes=["Вилка"]
        ),
        custom_drills=[
            dict(
                fen=chess.STARTING_FEN,
                solution_uci=["e2e4", "e7e5", "g1f3"],
                themes=["Развитие"],
                prompt="Займите центр",
                explanation="Контроль d5",
            )
        ],
        repertoire_updates=[
            dict(
                side="white",
                title="Открытые дебюты",
                fen=chess.STARTING_FEN,
                good_moves=["e4"],
                bad_moves=["f3"],
                idea_text="Развитие",
                stop_rule="Не открывайте диагональ к королю",
            )
        ],
        sparring_tasks=[
            dict(
                title="Практика",
                fen=chess.STARTING_FEN,
                side="white",
                bot_elo=1200,
                goal="win",
                hint="Центр",
            )
        ],
    )


def test_prescription_atomicity_and_dossier(client):
    plan = document()
    assert client.post("/api/coach/preview", json=plan).status_code == 200
    assert client.get("/api/puzzles/next?source=coach").json() is None
    for _ in range(2):
        assert client.post("/api/coach/plans", json=plan).status_code == 200
    assert len(client.get("/api/coach/plans").json()) == 1
    assert len(client.get("/api/studies?kind=repertoire").json()) == 1
    assert "[STOP]" in client.get("/api/studies/1").json()["tree"]["comment"]
    assert client.get("/api/coach/focus").json()["title"] == "Центр"
    assert client.get("/api/puzzles/next?source=coach").json()["prompt"] == "Займите центр"
    plan["custom_drills"][0]["solution_uci"] = ["e2e4", "e7e4"]
    assert client.post("/api/coach/plans", json=plan).status_code == 422
    client.post("/api/games/import", json={"pgn": PGN})
    client.patch(
        "/api/games/1/moves/1/note",
        json={"user_comment": "Мой комментарий", "psych_tags": ["Автопилот"]},
    )
    text = client.get("/api/coach/dossier/game/1").text
    assert "Автопилот" in text and "Мой комментарий" in text and "Qh4#" in text and "ACPL" in text
    config = client.get("/api/settings").json()
    client.put("/api/settings", json={**config, "username": "Student"})
    stats = client.get(
        "/api/repertoire/position", params={"fen": chess.STARTING_FEN, "side": "white"}
    ).json()
    assert stats["games"] == 1 and stats["loss_pct"] == 100
