import asyncio
from contextlib import asynccontextmanager

import chess
import pytest

from app.db.database import db
from app.services import cognitive_lab as lab


def ev(cp, *lines):
    return {"cp":cp,"pv":[lines[0][0]] if lines else [],"depth":16,"snapshot_complete":True,
            "top_lines":[{"cp":v,"pv":[m],"depth":16,"san":m} for m,v in lines]}


ROOT=ev(100,("e2e4",100),("d2d4",80),("a2a3",-200),("g1f3",50),("c2c4",40))
POSITIONS={
    ():ROOT,
    ("0000",):ev(0,("e7e5",0)),
    ("e2e4",):ev(100,("e7e5",100),("d7d5",100),("a7a6",350)),
    ("e2e4","e7e5"):ev(100,("g1f3",100)),
    ("e2e4","d7d5"):ev(100,("e4d5",100)),
    ("e2e4","d7d5","0000"):ev(-100,("d5e4",-100)),
    ("e2e4","a7a6"):ev(350,("d2d4",350)),
    ("a2a3",):ev(-200,("d7d5",-200),("a7a6",0)),
    ("a2a3","a7a6"):ev(0,("d2d4",0)),
    ("d2d4",):ev(80,("d7d5",80)),
    ("d2d4","d7d5"):ev(80,("g1f3",80)),
}


async def analyze(board,count=3):
    path=tuple(m.uci() for m in board.move_stack)
    if path not in POSITIONS:
        raise AssertionError(path)
    return POSITIONS[path]


def branch(*moves,evaluation="better"):
    return dict(moves=list(moves),evaluation=evaluation)


def diagnose(branches,final="e2e4",illegal=0):
    return asyncio.run(lab.diagnose(chess.Board(),"calc_tree",dict(branches=branches,final_move=final,illegal_attempts=illegal),ROOT,analyze))


@pytest.mark.parametrize("code,branches,final,illegal",[
    ("not_found_candidate",[branch("a2a3","a7a6",evaluation="equal")],"a2a3",0),
    ("visualization_error",[branch("e2e4","e7e5")],"e2e4",1),
    ("incomplete_calc",[branch("e2e4","d7d5")],"e2e4",0),
    ("missed_opponent_reply",[branch("e2e4","a7a6",evaluation="winning")],"e2e4",0),
    ("eval_error",[branch("e2e4","e7e5",evaluation="losing")],"e2e4",0),
    ("choice_error",[branch("e2e4","e7e5"),branch("a2a3","a7a6",evaluation="equal")],"a2a3",0),
    ("insufficient_control",[branch("a2a3","a7a6",evaluation="equal")],"a2a3",0),
])
def test_seven_causes(code,branches,final,illegal):
    result,causes,score,success=diagnose(branches,final,illegal)
    assert code in causes
    assert 0<=score<=100 and not success
    if code=="missed_opponent_reply":
        assert result["first_divergence"]["path"]==["e2e4"]
        assert result["first_divergence"]["gap_cp"]==250


def test_equivalent_alternative():
    result,causes,score,success=diagnose([branch("d2d4","d7d5")],"d2d4")
    assert result["final_loss"]==20
    assert "not_found_candidate" not in causes
    assert success


def test_illegal_branch():
    with pytest.raises(ValueError,match="Нелегальный"):
        diagnose([branch("e2e4","e2e5")])


@pytest.mark.parametrize("first,final,verdict",[
    ("a2a3","d2d4","improved_by_calc"),
    ("e2e4","a2a3","overthinking_hurt"),
    ("e2e4","d2d4","both_good"),
    ("a2a3","a2a3","both_bad"),
])
def test_intuition(first,final,verdict):
    data,*_=asyncio.run(lab.diagnose(chess.Board(),"intuition_vs_calc",{"intuition":{"move":first},"final_move":final},ROOT,analyze))
    assert data["verdict"]==verdict


def test_calibration():
    samples=[dict(confidence_pct=20,is_success=0),dict(confidence_pct=80,is_success=1),dict(confidence_pct=100,is_success=0)]
    report=lab.calibration(samples)
    assert [b["n"] for b in report["buckets"]]==[1,0,0,1,1]
    assert report["brier"]==pytest.approx((.04+.04+1)/3)
    assert report["ece"]==pytest.approx((.2+.2+1)/3)
    assert lab.calibration([])["brier"] is None


def test_api_session_and_skills(client,monkeypatch):
    @asynccontextmanager
    async def session(*args,**kwargs):
        yield object()

    async def fake(self,board,count=3):
        return await analyze(board,count)
    monkeypatch.setattr(lab,"engine_session",session)
    monkeypatch.setattr(lab.Analyzer,"__call__",fake)
    task=client.get("/api/cognitive/next",params={"mode":"candidates","source":"custom","fen":chess.STARTING_FEN})
    assert task.status_code==200,task.text
    data=task.json()
    assert "root" not in data and "top_lines" not in data
    submit={"token":data["token"],"confidence_pct":80,"payload":{"candidates":[{"move":"d2d4"},{"move":"e2e4"}]}}
    response=client.post("/api/cognitive/finish",json=submit)
    assert response.status_code==200,response.text
    assert response.json()["is_success"]
    assert client.post("/api/cognitive/finish",json=submit).status_code==400
    with db() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0]==18
        assert conn.execute("SELECT count(*) FROM cognitive_sessions").fetchone()[0]==1
        assert conn.execute("SELECT success FROM skill_opportunities WHERE source_type='cognitive' AND skill_id='calculation.candidates'").fetchone()[0]==1
    assert client.get("/api/cognitive/analytics").json()["calibration"]["brier"]==pytest.approx(.04)
    assert client.get("/api/coach/context/cognitive").status_code==200
