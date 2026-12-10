import json

from app.db.database import db
from conftest import PGN


def test_report_evidence_scores_streaks_and_sessions(client):
    config = client.get("/api/settings").json()
    client.put("/api/settings", json={**config, "username": "Student"})
    for i, result in enumerate(["1-0", "1-0", "1-0", "0-1", "0-1", "1-0"]):
        pgn = PGN.replace("12:00:00", f"12:{i:02}:00").replace("0-1", result)
        client.post("/api/games/import", json={"pgn": pgn}).raise_for_status()
    with db() as conn:
        for i in range(1, 7):
            conn.execute(
                """INSERT INTO reviews(game_id,ply,cp,mate,best,pv,loss,accuracy,label,motifs,cp_before,
                strict_accuracy,cpl_loss,is_top1,is_competitive,allowed_motifs,is_bad_exchange)
                VALUES(?,1,0,NULL,'e2e4','["e2e4"]',33,25,'Зевок','[]',600,15,600,0,0,?,1)""",
                (i, json.dumps(["Плохой размен"])),
            )
            conn.execute("UPDATE games SET reviewed=1 WHERE id=?", (i,))
    d = client.get("/api/analytics?min_moves=0").json()
    assert d["strict_accuracy"] == 15 and d["finishing_accuracy"] == 15 and d["combat_accuracy"] is None
    assert d["acpl"] == 600 and d["top1_rate"] == 0 and d["practical_accuracy"] == 25
    assert d["bad_exchanges"]["count"] == 6 and len(d["causes"][0]["examples"]) == 5
    assert len(d["blown_wins"]) == 2 and d["blown_wins"][0]["ply"] == 1
    assert [s["win_rate"] for s in d["streaks"]] == [0, 100]
    assert len(d["sessions"]) == 1 and d["session_position"][-1]["name"] == "4+"
    assert d["spent"][0]["blunder_rate"] == 100
    assert client.get("/api/analytics?side=black&min_moves=0").json()["games"] == 0
    r = client.post("/api/puzzles/personal?min_moves=0&last_n=2&theme=Плохой размен").json()
    assert r["added"] == 2
