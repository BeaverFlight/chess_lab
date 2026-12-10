import json
import sqlite3

import chess
import pytest
from app.db.database import db, rows
from app.services.ai_patcher import validated_game
from conftest import PGN

FEN = chess.STARTING_FEN


def envelope(actions):
    return (
        "Ответ тренера\n```json\n"
        + json.dumps(
            {
                "schema_version": "chesslab_patch_v2",
                "title": "Разбор",
                "summary_md": "План",
                "actions": actions,
            }
        )
        + "\n```\nГотово"
    )


def post(client, path, text, selected=None):
    result = client.post(
        "/api/coach/patch/" + path,
        json={"text": text, **({"selected": selected} if selected is not None else {})},
    )
    assert result.is_success, result.text
    return result.json()


def test_preview_apply_all_and_undo(client):
    client.post("/api/games/import", json={"pgn": PGN}).raise_for_status()
    with db() as conn:
        conn.execute(
            "INSERT INTO puzzles(external_id,fen,line,themes,rating,source,due) VALUES('existing',?,'[\"e2e4\"]','fork',1200,'lichess','2000')",
            (FEN,),
        )
    actions = [
        {
            "type": "annotate_game",
            "game_id": 1,
            "summary_md": "Итог",
            "takeaways": ["Смотри на диагонали"],
            "move_notes": [
                {
                    "ply": 1,
                    "comment": "Центр",
                    "arrows": [["e2", "e4", "green"]],
                    "highlights": [["e4", "yellow"]],
                    "variations": [{"label": "Развитие", "moves": ["e4", "e7e5"]}],
                }
            ],
        },
        {
            "type": "upsert_repertoire",
            "title": "Центр",
            "book": "Моя книга",
            "side": "white",
            "base_fen": FEN,
            "lines": [
                {
                    "moves": ["e4", "e7e5"],
                    "quality": "good",
                    "arrows": [["e2", "e4", "green"]],
                }
            ],
        },
        {
            "type": "create_study",
            "title": "Глава",
            "book": "Моя книга",
            "pgn": "1. e4 (1. d4 d5) e5 *",
        },
        {
            "type": "create_master_lesson",
            "title": "Урок",
            "collection": "Учебные",
            "white": "А",
            "black": "Б",
            "side": "white",
            "pgn": PGN,
            "stops": [
                {
                    "ply": 0,
                    "question": "Как развиваться?",
                    "accepted_moves": ["e4", "d2d4"],
                    "explanation": "Борьба за центр",
                }
            ],
        },
        {
            "type": "create_puzzles",
            "items": [
                {
                    "fen": FEN,
                    "moves": ["e4", "e7e5"],
                    "themes": ["fork"],
                    "source_game_id": 1,
                    "prompt": "Ход",
                    "explanation": "Идея",
                }
            ],
        },
        {
            "type": "create_sparring",
            "items": [
                {
                    "title": "Позиция",
                    "fen": FEN,
                    "side": "white",
                    "goal": "win_cleanly",
                    "hint": "Центр",
                    "bot_elo": 1300,
                }
            ],
        },
        {
            "type": "set_weekly_plan",
            "focus_title": "Центр",
            "rules_before_move": ["Проверь шахи"],
            "recommended_themes": ["fork"],
            "daily_quota": {"puzzles": 5},
        },
        {
            "type": "create_woodpecker_set",
            "title": "Тест",
            "themes": ["fork"],
            "min_rating": 900,
            "max_rating": 1500,
            "size": 1,
        },
    ]
    text = envelope(actions)
    preview = post(client, "preview", text)
    assert [x["status"] for x in preview["actions"]] == ["ok"] * 8, preview
    assert not rows("SELECT * FROM coach_patches")
    assert not rows("SELECT * FROM game_annotations")
    applied = post(client, "apply", text, list(range(8)))
    assert applied["id"] and len(applied["actions"]) == 8
    assert client.get("/api/coach/focus").json()["daily_quota"]["puzzles"] == 5
    assert json.loads(rows("SELECT content FROM master_lessons")[0]["content"])[0][
        "accepted_moves"
    ] == ["e2e4", "d2d4"]
    assert post(client, "apply", text, [0])["actions"][0]["status"] == "warning"
    g = client.get("/api/games/1").json()
    assert g["annotations"][1]["variations"][0]["moves"] == ["e2e4", "e7e5"]
    for _ in range(2):
        client.post(f"/api/coach/patch/{applied['id']}/undo").raise_for_status()
    for table in (
        "studies",
        "master_lessons",
        "prescriptions",
        "woodpecker_sets",
        "game_annotations",
    ):
        assert not rows("SELECT * FROM " + table)
    assert len(rows("SELECT * FROM puzzles")) == 1
    assert len(rows("SELECT * FROM sparring_positions")) == 11


def test_partial_apply_and_preserve_later_changes(client):
    valid = {"type": "create_study", "title": "Урок", "book": "Книга", "pgn": "1. d4 *"}
    text = envelope(
        [
            {
                "type": "create_puzzles",
                "items": [
                    {
                        "fen": FEN,
                        "moves": ["e4", "e2e5"],
                        "themes": [],
                        "prompt": "?",
                        "explanation": "!",
                    }
                ],
            },
            valid,
            valid,
        ]
    )
    p = post(client, "preview", text)
    assert p["actions"][0]["status"] == "error" and "e2e5" in p["actions"][0]["reason"]
    result = post(client, "apply", text, [0, 1])
    assert [r["title"] for r in rows("SELECT title FROM studies")] == ["Урок"]
    with db() as conn:
        conn.execute("UPDATE studies SET title='Личная правка'")
    assert client.post(f"/api/coach/patch/{result['id']}/undo").status_code == 400
    assert rows("SELECT title FROM studies")[0]["title"] == "Личная правка"


@pytest.mark.parametrize(
    "pgn",
    ["1. e4 e5 2. Ke4 *", "1. e4 (1. d4 d5 2. Qh7) *", "1. e4 nonsense *", "1. -- *"],
)
def test_bad_pgn(pgn):
    with pytest.raises(ValueError):
        validated_game(pgn)


def test_layers_and_private_settings(client, tmp_path):
    client.post("/api/games/import", json={"pgn": PGN}).raise_for_status()
    note = {
        "history": ["e4", "e7e5"],
        "comment": "Мой вариант",
        "marks": [{"orig": "c4", "dest": "f7", "brush": "red"}],
    }
    for _ in range(2):
        client.put("/api/games/1/annotation", json=note).raise_for_status()
    assert len(client.get("/api/games/1").json()["annotations"]) == 1
    with sqlite3.connect(tmp_path / "library.sqlite3") as c:
        assert c.execute("pragma journal_mode").fetchone()[0] == "wal"
        assert c.execute("pragma user_version").fetchone()[0] == 2
        assert not c.execute(
            "select name from sqlite_master where name='games'"
        ).fetchone()
    cfg = client.get("/api/settings").json()
    cfg.update(
        llm_base_url="http://localhost:11434/v1",
        llm_model="model",
        llm_api_key="sensitive-test-key",
    )
    assert "sensitive-test-key" not in client.put("/api/settings", json=cfg).text
    assert "sensitive-test-key" not in client.get("/api/settings").text


def test_context_engine_and_reanalysis(client):
    import os

    path = os.environ.get("STOCKFISH_PATH")
    if not path:
        pytest.skip("Нужен локальный Stockfish")
    cfg = client.get("/api/settings").json() | {
        "engine_path": path,
        "quick_depth": 3,
        "deep_depth": 5,
    }
    client.put("/api/settings", json=cfg).raise_for_status()
    client.post("/api/games/import", json={"pgn": PGN}).raise_for_status()
    client.patch(
        "/api/games/1/moves/1/note",
        json={"user_comment": "опасная диагональ", "psych_tags": []},
    ).raise_for_status()
    p = client.get(
        "/api/coach/context/position", params={"fen": FEN, "game_id": 1, "ply": 0}
    )
    assert p.is_success, p.text
    assert "опасная диагональ" in p.text and "3. " in p.text
    assert "Угроза при передаче хода:" in p.text and "пешка e2" in p.text
    result = post(
        client,
        "apply",
        envelope(
            [
                {
                    "type": "annotate_game",
                    "game_id": 1,
                    "move_notes": [{"ply": 1, "comment": "ИИ"}],
                }
            ]
        ),
        [0],
    )
    assert result["id"]
    import asyncio

    from app.config import settings
    from app.engine.evaluator import review
    from app.engine.uci_manager import UciEngine

    async def evaluate():
        async with UciEngine.open(path) as engine:
            await review(1, engine, settings())

    asyncio.run(evaluate())
    g = client.get("/api/coach/context/game/1")
    assert g.is_success, g.text
    assert "Полный PGN" in g.text and "опасная диагональ" in g.text
    assert [
        r["author"] for r in rows("SELECT author FROM game_annotations ORDER BY id")
    ] == ["blind", "coach"]


def test_existing_chapter_merge_and_undo(client):
    original = client.post(
        "/api/studies",
        json={
            "title": "Личная глава",
            "kind": "repertoire",
            "side": "white",
            "book": "Книга",
            "pgn": "1. e4 {моя заметка} e5 *",
        },
    ).json()
    pos = chess.Board()
    pos.push_san("e4")
    text = envelope(
        [
            {
                "type": "upsert_repertoire",
                "title": "Добавление",
                "book": "Моя книга",
                "side": "white",
                "target_study_id": original["id"],
                "base_fen": pos.fen(),
                "lines": [
                    {"moves": ["c5", "Nf3"], "quality": "bad", "stop_rule": "Пример"}
                ],
            }
        ]
    )
    result = post(client, "apply", text, [0])
    chapter = client.get("/api/studies/" + str(original["id"])).json()
    assert (
        chapter["title"] == "Личная глава"
        and "моя заметка" in chapter["pgn"]
        and "c5" in chapter["pgn"]
    )
    client.post(f"/api/coach/patch/{result['id']}/undo").raise_for_status()
    assert (
        client.get("/api/studies/" + str(original["id"])).json()["pgn"]
        == original["pgn"]
    )


def test_old_plan_in_drawer(client):
    text = json.dumps(
        {
            "schema_version": "coach_prescription_v1",
            "summary": "Практика",
            "tasks": [{"title": "Центр", "instruction": "Объясни план"}],
        }
    )
    assert post(client, "preview", text)["actions"][0]["status"] == "ok"
    imported = post(client, "apply", text, [0])
    assert client.get("/api/coach/plans").json()[0]["tasks"][0]["title"] == "Центр"
    client.post(f"/api/coach/patch/{imported['id']}/undo").raise_for_status()
    assert not client.get("/api/coach/plans").json()


def test_direct_message_uses_configured_provider(client, monkeypatch):
    from types import SimpleNamespace

    import httpx
    from app.api import coach

    cfg = client.get("/api/settings").json()
    cfg.update(
        llm_base_url="http://localhost:11434/v1",
        llm_model="local",
        llm_api_key="test-key",
    )
    client.put("/api/settings", json=cfg).raise_for_status()
    calls = []

    class Provider:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def post(self, url, **kwargs):
            calls.append((url, kwargs))
            return httpx.Response(
                200,
                request=httpx.Request("POST", url),
                json={"choices": [{"message": {"content": "Разбор позиции"}}]},
            )

    monkeypatch.setattr(
        coach, "httpx", SimpleNamespace(AsyncClient=Provider, HTTPError=httpx.HTTPError)
    )
    result = client.post("/api/coach/direct", json={"text": "Проверенный пакет"})
    assert result.json() == {"text": "Разбор позиции"}
    url, options = calls[0]
    assert (
        url == "http://localhost:11434/v1/chat/completions"
        and options["headers"]["Authorization"] == "Bearer test-key"
    )
    assert options["json"]["messages"] == [
        {"role": "user", "content": "Проверенный пакет"}
    ]
    assert not rows("SELECT * FROM coach_patches")


def test_upgrade_from_v4_preserves_review_and_clock(tmp_path, monkeypatch):
    import json
    from pathlib import Path

    from app.db.database import migrate

    monkeypatch.setenv("CHESSLAB_DATA", str(tmp_path))
    with sqlite3.connect(tmp_path / "chesslab.sqlite3") as conn:
        conn.executescript(
            (Path(__file__).parents[1] / "app/db/schema.sql").read_text()
        )
        assert conn.execute("pragma user_version").fetchone()[0] == 4
        conn.execute(
            """INSERT INTO games(fingerprint,white,black,result,played,opening,eco,control,category,start_fen,pgn,reviewed)
                     VALUES('abc','A','B','*','2020','','','','',?,'1. e4 *',1)""",
            (FEN,),
        )
        conn.execute(
            """INSERT INTO moves(game_id,ply,side,san,uci,fen,piece,phase,user_comment,psych_tags) VALUES(1,1,'white','e4','e2e4',?,'p','Дебют','План','["Автопилот"]')""",
            (FEN,),
        )
        conn.execute(
            "INSERT INTO jobs(status,total,telemetry) VALUES('finished',1,'{}')"
        )
        conn.execute(
            "INSERT INTO puzzles(external_id,fen,line,themes,source,due,card) VALUES('old',?,'[]','','personal','2030','saved')",
            (FEN,),
        )
    migrate()
    migrate()
    assert rows("SELECT reviewed FROM games")[0]["reviewed"] == 1
    assert rows("SELECT due,card FROM puzzles") == [{"due": "2030", "card": "saved"}]
    assert rows("SELECT telemetry FROM jobs")[0]["telemetry"] == "{}"
    assert [
        json.loads(r["content"])["psych_tags"]
        for r in rows("SELECT content FROM game_annotations")
    ] == [["Автопилот"]]


@pytest.mark.parametrize(
    ("action_type", "path", "mode"),
    [
        ("create_exchange_drills", "exchanges", "exchange"),
        ("create_blunder_drills", "blunders", "blunder_check"),
        ("create_prophylaxis_drills", "prophylaxis", "prophylaxis"),
    ],
)
def test_specialised_ai_drill_actions(client, action_type, path, mode):
    fen = "rnbqkbnr/ppp1pppp/8/3p4/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2"
    text = envelope(
        [
            {
                "type": action_type,
                "items": [
                    {
                        "fen": fen,
                        "moves": ["c3"],
                        "themes": ["personal", "coach"],
                        "prompt": "Найдите точное решение",
                        "explanation": "Ход учитывает особенности позиции.",
                    }
                ],
            }
        ]
    )
    assert post(client, "preview", text)["actions"][0]["status"] == "ok"
    assert not any(card["source"] == "coach" for card in client.get(f"/api/training/{path}").json())
    applied = post(client, "apply", text, [0])
    assert applied["actions"][0]["status"] == "ok"
    assert rows("SELECT mode FROM puzzles WHERE source='coach'") == [{"mode": mode}]
    assert any(card["source"] == "coach" for card in client.get(f"/api/training/{path}").json())
    client.post(f"/api/coach/patch/{applied['id']}/undo").raise_for_status()
    assert not rows("SELECT * FROM puzzles WHERE source='coach'")
    assert not any(card["source"] == "coach" for card in client.get(f"/api/training/{path}").json())
