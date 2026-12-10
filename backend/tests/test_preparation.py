import json
from concurrent.futures import ThreadPoolExecutor

import chess
import pytest

from app.db.database import db, one
from app.services.preparation import book_exit, book_graph, measurements

BASE = "/api/analytics"
LINE = "1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 5. O-O Be7 6. Re1 b5 7. Bb3 d6 8. c3 O-O *"


def add_game(client, day=1, black=False, control="300", correct=False):
    white, other = ("Rival", "Hero") if black else ("Hero", "Rival")
    pgn = (
        f'[White "{white}"]\n[Black "{other}"]\n[Date "2025.09.{day:02d}"]\n[Opening "Испанская партия"]\n[TimeControl "{control}"]\n[Result "*"]\n\n'
        + LINE
    )
    client.post("/api/games/import", json={"pgn": pgn}).raise_for_status()
    with db() as conn:
        key = conn.execute("SELECT max(id) FROM games").fetchone()[0]
        conn.execute("UPDATE games SET reviewed=1 WHERE id=?", (key,))
        for ply in range(1, 17):
            move = conn.execute(
                "SELECT * FROM moves WHERE game_id=? AND ply=?", (key, ply)
            ).fetchone()
            board = chess.Board(move["fen"])
            best = move["uci"] if correct or ply != 1 else "d2d4"
            after = board.copy()
            after.push_uci(best)
            reply = "d7d5" if ply == 1 else next(iter(after.legal_moves)).uci()
            conn.execute(
                """INSERT INTO reviews(game_id,ply,cp,best,pv,loss,accuracy,label,motifs,
               cp_before,cpl_loss,critical_gap_cp,refutation_pv) VALUES(?,?,?,?,?,0,90,'Точно','[]',?,?,?,?)""",
                (
                    key,
                    ply,
                    50 if ply == 8 else 0,
                    best,
                    json.dumps([best, reply]),
                    0,
                    130 if ply == 1 and not correct else 0,
                    160 if ply == 1 else None,
                    json.dumps(["c7c5"]) if ply == 1 else "[]",
                ),
            )
    return key


def profile(client):
    cfg = client.get("/api/settings").json()
    client.put("/api/settings", json={**cfg, "username": "Hero"}).raise_for_status()


def test_separate_non_overlapping_windows_and_coverage(client):
    assert client.get(BASE + "/preparation").json()["needs_side"]
    profile(client)
    for day in range(1, 11):
        add_game(client, day, correct=day <= 5)
    add_game(client, 11, control="900", correct=True)
    with db() as conn:
        conn.execute(
            "INSERT INTO studies(title,kind,side,pgn) VALUES('Ответ на e5','repertoire','white','1. e4 e5 2. Bc4 *')"
        )
    report = client.get(BASE + "/preparation?window=5").json()
    assert report["games"] == report["coverage"] == 11
    sessions = {s["category"]: s["metrics"] for s in report["sessions"]}
    critical = sessions["Блиц"][0]
    assert critical["current"]["n"] == critical["previous"]["n"] == 5
    assert (
        critical["current"]["successes"] == 0 and critical["previous"]["successes"] == 5
    )
    assert critical["delta"] == -100 and len(critical["current"]["examples"]) == 3
    assert sessions["Рапид"][0]["previous"]["pct"] is None
    assert sessions["Блиц"][2]["current"]["n"] == 5
    op = report["openings"][0]
    assert op["exits"] == {"own": 11} and op["examples"][0]["ply"] == 3
    assert op["n"] == 11 and op["delta_cp"] == 50
    assert client.get(BASE + "/preparation?side=black").json()["games"] == 0
    coach = client.get("/api/coach/context/preparation?window=5&category=Рапид")
    assert "chesslab_patch_v2" in coach.text and '"games":1' in coach.text


def test_book_leaves_transposition_and_black_perspective(client):
    key = add_game(client, black=True)
    with db() as conn:
        # A chapter starts after the opening, reached by transposition.
        board = chess.Board()
        for m in ("Nf3", "Nc6", "e4", "e5"):
            board.push_san(m)
        pgn = f'[SetUp "1"]\n[FEN "{board.fen()}"]\n\n3. Bb5 a6 *'
        conn.execute(
            "INSERT INTO studies(title,kind,side,pgn) VALUES('Табия','repertoire','black',?)",
            (pgn,),
        )
        graph = book_graph(conn)
        moves = conn.execute(
            "SELECT * FROM moves WHERE game_id=? ORDER BY ply", (key,)
        ).fetchall()
        assert book_exit(graph, "black", moves) == ("end", 6)
        assert book_exit(graph, "black", moves[:6]) == ("inside", None)
        conn.execute(
            "UPDATE reviews SET cp_before=210 WHERE game_id=? AND ply=7", (key,)
        )
        conn.execute("UPDATE reviews SET cp=110 WHERE game_id=? AND ply=12", (key,))
    result = client.get(BASE + "/preparation?side=black").json()["openings"][0]
    assert result["delta_cp"] == 100 and result["n"] == 1
    with db() as conn:
        conn.execute("UPDATE studies SET pgn='1. d4 d5 *'")
        assert book_exit(book_graph(conn), "black", moves) == ("opponent", 0)
        conn.execute("UPDATE reviews SET cp=-100000 WHERE game_id=? AND ply=6", (key,))
    assert client.get(BASE + "/preparation?side=black").json()["openings"][0]["n"] == 0


def test_missing_scores_break_recovery_and_black_thresholds():
    row = dict(
        spent=None,
        clock=None,
        mate=None,
        mate_before=None,
        side="black",
        cp_before=-200,
        cp=-150,
        critical_gap_cp=None,
        cpl_loss=130,
        uci="a7a6",
        best="a7a6",
    )
    moves = [row, {**row, "cp_before": None}, {**row, "cp": -149, "cpl_loss": 0}]
    assert [(metric, ok) for metric, _, ok in measurements("black", moves)] == [
        ("advantage", True),
        ("advantage", False),
    ]


@pytest.mark.parametrize(
    ("candidate", "alternative", "reply", "rank", "reply_match"),
    [
        ("e4", "d4", "c5", "second", True),
        ("d4", None, "Nf6", "first", False),
        ("Nf3", "c4", "d5", "absent", None),
    ],
)
def test_journal_feedback_and_snapshot(
    client, candidate, alternative, reply, rank, reply_match
):
    key = add_game(client)
    path = BASE + f"/journal/{key}/1"
    before = client.get(path).json()
    assert (
        before["feedback"] is None and "best" not in before and "played" not in before
    )
    body = dict(
        candidate=candidate, alternative=alternative, reply=reply, estimate="equal"
    )
    for bad in (
        {**body, "reply": "Qh8"},
        {**body, "alternative": candidate},
        {**body, "candidate": "--"},
        {**body, "reply": None},
    ):
        assert client.post(path, json=bad).status_code == 400
    with ThreadPoolExecutor(max_workers=2) as pool:
        result = list(pool.map(lambda _: client.post(path, json=body).json(), range(2)))
    assert result[0] == result[1]
    saved = result[0]["feedback"]
    assert (
        saved["candidate_result"] == rank
        and saved["reply_match"] is reply_match
        and saved["estimate_match"]
    )
    assert client.post(path, json={**body, "estimate": "better"}).status_code == 400
    with db() as conn:
        conn.execute("DELETE FROM reviews WHERE game_id=?", (key,))
    assert client.get(path).json()["feedback"] == saved
    report = client.get(BASE + "/preparation?side=white").json()
    assert report["journal_counts"]["total"] == 1 and report["journal_counts"][
        "replies"
    ] == int(reply_match is not None)
    assert report["history"][0]["game_id"] == key
    assert client.get(BASE + "/journal/999/1").status_code == 404


def test_v9_upgrade_preserves_existing_moves(client):
    from app.db.database import migrate

    key = add_game(client)
    with db() as conn:
        conn.execute(
            "UPDATE moves SET user_comment='Моя заметка' WHERE game_id=? AND ply=1",
            (key,),
        )
        conn.execute("DROP TABLE calculation_journal")
        conn.execute("PRAGMA user_version=9")
    migrate()
    assert (
        one("SELECT user_comment FROM moves WHERE game_id=? AND ply=1", (key,))[
            "user_comment"
        ]
        == "Моя заметка"
    )
    assert client.get(BASE + f"/journal/{key}/1").status_code == 200


def test_quick_moves_with_time_and_forced_mate_opportunities():
    m = dict(
        side="black",
        cp_before=-99996,
        cp=-100000,
        cpl_loss=0,
        uci="e2e1q",
        best="e2e1q",
        critical_gap_cp=None,
        clock=60,
        spent=3,
        mate_before=-4,
        mate=0,
    )
    assert [
        (k, ok) for k, _, ok in measurements("black", [m]) if k in ("mate", "quick")
    ] == [("quick", True), ("mate", True)]
    assert [
        (k, ok)
        for k, _, ok in measurements("black", [{**m, "clock": 59, "mate": None}])
        if k in ("mate", "quick")
    ] == [("mate", False)]
    assert [
        k
        for k, _, _ in measurements("black", [{**m, "spent": None, "mate_before": 1}])
        if k in ("quick", "mate")
    ] == []
