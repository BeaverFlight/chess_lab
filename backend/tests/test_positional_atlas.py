import chess
import pytest

from app.db.database import db
from app.engine.position_features import PositionFeatureExtractor, pos_key
from app.engine.positional_detectors import PositionalDetector
from app.services.position_atlas import distance


def test_features():
    extract=PositionFeatureExtractor().extract
    board=chess.Board("4k3/8/8/3N4/2P5/8/8/R3K3 w - - 0 1")
    result=extract(board)
    assert "knight_outpost" in result["white"]["tags"]
    assert "rook_open_file" in result["white"]["tags"]
    assert result["white"]["pawn_structure"]["isolated"]==["c4"]
    assert result["white"]["pawn_structure"]["passed"]==["c4"]
    assert len(result["vector"])==28 and all(0<=x<=1 for x in result["vector"])
    bad=extract(chess.Board("4k3/8/8/8/8/2P1P3/3P4/2B1K3 w - - 0 1"))
    assert bad["white"]["pieces"]["c1"]["bad"]
    with_shield=extract(chess.Board("r2qk2r/ppp2ppp/8/8/8/8/PP3PPP/R2Q1RK1 w kq - 0 1"))
    without=extract(chess.Board("r2qk2r/ppp2ppp/8/8/8/8/PP6/R2Q1RK1 w kq - 0 1"))
    assert len(with_shield["white"]["king"]["shield"])>len(without["white"]["king"]["shield"])
    assert with_shield["white"]["scores"]["king_safety"]>without["white"]["scores"]["king_safety"]


def test_pos_key_ignores_clocks():
    a=chess.Board()
    b=chess.Board(a.fen().rsplit(" ",2)[0]+" 10 20")
    assert pos_key(a)==pos_key(b)
    assert PositionFeatureExtractor().extract(a)["vector"]==PositionFeatureExtractor().extract(b)["vector"]


def test_detector_guard():
    board=chess.Board()
    review=dict(cp_before=20,cp=-400,cpl_loss=420,mate_before=None,mate=None,best="e2e4",
                pv=["e2e4","e7e5","g1f3"],refutation_pv=["e7e5","g1f3"])
    detector=PositionalDetector()
    assert len(detector.registry)==10
    assert detector.detect(board,"a2a3",review)==[]
    assert detector.detect(board,"a2a3",{**review,"cp":-50,"cpl_loss":70,"mate":-2})==[]
    assert detector.detect(board,"a2a3",{**review,"cp":-50,"cpl_loss":70,"pv":["e2e4"]})==[]
    assert detector.detect(board,"a2a3",{**review,"cp":-50,"cpl_loss":70,"allowed_motifs":["Допущенная вилка"]})==[]


def test_quiet_missed_open_file():
    board=chess.Board("4k3/pp3ppp/8/8/8/8/PP3PPP/R3K3 w - - 0 1")
    review=dict(cp_before=60,cp=0,cpl_loss=60,mate_before=None,mate=None,best="a1c1",
                pv=["a1c1","e8e7","h2h3","e7e8"],
                refutation_pv=["e8e7","h2h3","e7e8"])
    found=PositionalDetector().detect(board,"a2a3",review)
    assert any(f["detector_id"]=="missed_open_file" for f in found)
    assert all(f["is_heuristic"] and f["leaf_plies"]>=3 for f in found)
    assert PositionalDetector().detect(board,"a2a3",{**review,"cpl_loss":500})==[]


def test_weight_presets():
    a=[0.0]*28
    b=a.copy();b[5]=1
    c=a.copy();c[0]=.8
    assert distance(a,b)>distance(a,c)
    assert distance(a,b,"piece_activity")<distance(a,c,"piece_activity")
    assert distance(a,b,"structure_first")>distance(a,c,"structure_first")


def test_search_and_chapters(client):
    from conftest import PGN
    pgn=PGN.replace("0-1","*").split("1. f3")[0]+"1. e4 e5 2. Nf3 Nc6 *"
    client.post("/api/games/import",json={"pgn":pgn}).raise_for_status()
    first=client.post("/api/atlas/reindex")
    first.raise_for_status()
    assert first.json()["positions"]>0
    second=client.post("/api/atlas/reindex").json()
    assert second["changed"]==0
    assert second['error_count']==first.json()['error_count']
    assert second["positions"]==first.json()["positions"]
    exact=client.post("/api/atlas/search",json={"mode":"exact","fen":chess.STARTING_FEN,"sources":["game"]})
    exact.raise_for_status()
    assert exact.json()["items"][0]["similarity"]==100
    assert exact.json()["items"][0]["occurrences"][0]["ply"]==0
    related=client.post("/api/atlas/search",json={"fen":chess.STARTING_FEN,"sources":["game"]}).json()["items"]
    assert related[0]["similarity"]==100
    filtered=client.get('/api/atlas/related',params={'fen':chess.STARTING_FEN,'game_id':1}).json()['items']
    assert all(o['source_type']!='game' or o['source_id']!=1 for item in filtered for o in item['occurrences'])
    assert client.get('/api/atlas/puzzle/lib:1').status_code==200
    assert all(a["similarity"]>=b["similarity"] for a,b in zip(related,related[1:]))
    for p in "BNRQPK":
        response=client.get("/api/analytics/piece-lab/"+p+"?rated_only=false&min_moves=0")
        response.raise_for_status()
        assert len(response.json()["scores"])==6
        assert all(s["value"] is None or 0<=s["value"]<=100 for s in response.json()["scores"])
    result=client.post("/api/textbook/rebuild")
    result.raise_for_status()
    assert len(result.json())==6
    assert len(client.get("/api/textbook").json())==6
    move=client.get("/api/atlas/game/1/1")
    move.raise_for_status()
    assert len(move.json()["delta"])==10
    with db() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0]==17


def test_atlas_does_not_hold_writer_lock_during_chess_calculation(client, monkeypatch):
    import sqlite3
    from app.config import data_dir
    from app.services import position_atlas

    from conftest import PGN
    pgn=PGN.replace("0-1","*").split("1. f3")[0]+"1. e4 e5 2. Nf3 Nc6 *"
    client.post("/api/games/import",json={"pgn":pgn}).raise_for_status()

    checked=set()
    def competing_writer(stage):
        if stage in checked:
            return
        # Simulate another connection saving an engine cache entry while
        # the expensive part of indexing is in progress.
        with sqlite3.connect(data_dir()/"chesslab.sqlite3",timeout=.2) as connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("INSERT INTO eval_cache(key,value) VALUES(?,?)",("atlas-test-"+stage,"{}"))
        checked.add(stage)

    original_extract=position_atlas.PositionFeatureExtractor.extract
    original_findings=position_atlas._prepare_findings

    def extract(self,board):
        competing_writer("features")
        return original_extract(self,board)

    def findings(game_id,moves):
        competing_writer("detectors")
        return original_findings(game_id,moves)

    monkeypatch.setattr(position_atlas.PositionFeatureExtractor,"extract",extract)
    monkeypatch.setattr(position_atlas,"_prepare_findings",findings)
    result=client.post("/api/atlas/reindex")
    result.raise_for_status()
    assert result.json()["error_count"]==0
    assert checked=={"features","detectors"}
    with db() as conn:
        assert conn.execute("SELECT count(*) FROM eval_cache WHERE key LIKE 'atlas-test-%'").fetchone()[0]==2


def test_atlas_background_job_progress_and_duplicate_start(client,monkeypatch):
    from threading import Event
    from time import monotonic,sleep
    from app.services import position_atlas

    entered,release=Event(),Event()
    original=position_atlas.PositionFeatureExtractor.extract

    def extract(self,board):
        if not entered.is_set():
            entered.set()
            assert release.wait(10)
        return original(self,board)

    monkeypatch.setattr(position_atlas.PositionFeatureExtractor,"extract",extract)
    first=client.post("/api/atlas/reindex/start")
    first.raise_for_status()
    job=first.json()
    try:
        assert entered.wait(5)
        assert job["status"]=="running"
        current=client.get("/api/atlas/reindex/status").json()
        assert current["status"]=="running"
        assert current["progress"]["total"]>0
        again=client.post("/api/atlas/reindex/start").json()
        assert again["job_id"]==job["job_id"]
        # The server remains responsive while extraction is deliberately stalled.
        assert client.get("/api/atlas/catalog").status_code==200
    finally:
        release.set()
        deadline=monotonic()+30
        while monotonic()<deadline:
            current=client.get("/api/atlas/reindex/status").json()
            if current["status"]!="running":
                break
            sleep(.05)
    assert current["status"]=="complete",current
    assert current["progress"]["positions"]>0
    assert current["progress"]["sources"]==current["progress"]["total"]
