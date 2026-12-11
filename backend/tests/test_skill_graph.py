import json
import chess
import pytest
from app.db.database import db
from app.services import skill_graph as sg

def test_smoothing_and_transfer():
    assert sg.bayesian_score(1,1)==pytest.approx(55.5555556)
    assert sg.bayesian_score(45,50)>80
    assert sg.bayesian_score(90,100)>sg.bayesian_score(5,15)+40
    a=sg.assessment({"puzzle":(45,50),"game":(5,15)})
    assert a["transfer_gap"]>=20
    assert "редко применяется" in a["interpretation_ru"]
    assert sg.assessment({})["total_opportunities"]==0

def test_taxonomy_root_and_history(client):
    with db() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0]==16
        assert conn.execute("SELECT count(*) FROM skills").fetchone()[0]==36
        assert conn.execute("SELECT count(*) FROM skill_dependencies").fetchone()[0]>=25
        for i in range(10):
            sg.record_opportunity("calculation.visualization","cognitive",str(i),chess.STARTING_FEN,False,connection=conn)
        sg.recalculate(conn,True)
        causes=sg.find_root_causes("calculation.depth",conn)
        assert causes[0]["skill_id"]=="calculation.visualization"
        sg.recalculate(conn,True)
        assert conn.execute("SELECT count(*) FROM skill_history WHERE skill_id='calculation.visualization'").fetchone()[0]==1
    graph=client.get("/api/skills/graph")
    assert graph.status_code==200
    assert len(graph.json()["categories"])==6
    assert sum(len(x["children"]) for x in graph.json()["categories"])==30
    assert client.get("/api/skills/unknown").status_code==404

def test_game_opportunities_success_and_failure(client):
    board=chess.Board("4k3/8/2q5/8/4N3/8/8/4K3 w - - 0 1")
    # Nd6+ forks the king on e8 and queen on c6? Knight d6 attacks e8,
    # b7, f7, b5, c8, e4, f5, c4. Use a queen on f7 instead.
    board=chess.Board("4k3/5q2/8/8/4N3/8/8/4K3 w - - 0 1")
    game=dict(id=65,side="white",white_elo=1000,black_elo=1000,played="2026-01-01")
    review=dict(side="white",fen=board.fen(),best="e4d6",pv=json.dumps(["e4d6"]),cp_before=150,cp=150,
                mate_before=None,mate=None,cpl_loss=0,loss=0,critical_gap_cp=120,phase="middle",allowed_motifs="[]")
    with db() as conn:
        sg.extract_game_opportunities(conn,game,[dict(review,ply=1,uci="e4d6"),dict(review,ply=3,uci="e4c3",cp=-150,cpl_loss=300,loss=20)])
        sg.extract_game_opportunities(conn,game,[dict(review,ply=1,uci="e4d6")])
        got=conn.execute("SELECT success FROM skill_opportunities WHERE skill_id='tactics.forks' ORDER BY ply").fetchall()
        assert [r[0] for r in got]==[1,0]
    data=client.get("/api/skills/tactics.forks").json()
    assert data["breakdown"]["game"]["n"]==2
    assert len(data["evidence"]["0"])==1
    assert len(data["evidence"]["1"])==1
