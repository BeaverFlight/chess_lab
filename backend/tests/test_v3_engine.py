import chess
import pytest
from app.engine.evaluator import grade
from app.db.database import db


def value(cp,mate=None):
    return dict(cp=cp,mate=mate,pv=[])


@pytest.mark.parametrize("white",[True,False])
def test_grades(white):
    sign=1 if white else -1
    def score(a,b,old=None,new=None):
        return grade(value(a*sign,None if old is None else old*sign),value(b*sign,None if new is None else new*sign),white,"x")
    grade1=score(1400,900)
    assert grade1["cpl_loss"]==500 and grade1["strict_accuracy"]==pytest.approx(10.5399,rel=.001)
    assert grade1["label"]=="Нечёткое добивание" and not grade1["is_competitive"]
    assert score(100000,1490,2)["cpl_loss"]==350
    assert score(100000,100000,2,5)["cpl_loss"]==150
    assert score(0,-100000,None,-2)["cpl_loss"]==1000
    assert score(400,392)["is_top1"] and score(400,392)["is_competitive"]


def test_tension_and_resume(client):
    board=chess.Board()
    for san in ("e4","d5","Nc3"):board.push_san(san)
    cells=client.get("/api/engine/tension",params={"fen":board.fen()}).json()
    assert any(c["square"]=="e4" and "d5" in c["black_attackers"] and "c3" in c["white_attackers"] for c in cells)
    from conftest import PGN
    client.post("/api/games/import",json={"pgn":PGN})
    with db() as conn:
        conn.execute("INSERT INTO jobs(status,total,selected_ids) VALUES('interrupted',1,'[1]')")
    conf=client.get("/api/settings").json()
    client.put("/api/settings",json={**conf,"engine_path":"/missing"})
    assert client.post("/api/engine/jobs",json={"resume_id":1}).json()["id"]==2
    client.get("/api/engine/jobs/2/events")
    with db() as conn:conn.execute("UPDATE games SET reviewed=1")
    assert client.post("/api/engine/jobs",json={}).status_code==400


def test_filtered_import(client):
    from conftest import PGN
    client.post("/api/games/import",json={"pgn":PGN.replace('[Event', '[WhiteElo "1450"]\n[Termination "checkmate"]\n[Event')})
    g=client.get("/api/games/1").json()
    assert (g["white_elo"],g["termination"],g["ply_count"])==(1450,"checkmate",4)
    assert client.get("/api/analytics").json()["games"]==0
    assert client.get("/api/analytics?min_moves=2&last_n=1").json()["games"]==1
    with db() as conn:conn.execute("UPDATE games SET is_rated=0")
    assert client.get("/api/analytics?min_moves=0").json()["games"]==0
