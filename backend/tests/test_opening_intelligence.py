"""Opening Intelligence: graph identity, migration, analytics, content and training."""
import io
import json

import chess
import chess.pgn
import pytest

from app.db.database import db, library_db, migrate
from app.services import opening_intelligence as oi
from app.services.pgn_importer import store_game


def study(client, pgn, side="white"):
    response=client.post("/api/studies",json={"title":"Тест","kind":"repertoire","side":side,"pgn":pgn})
    assert response.status_code==200,response.text
    return response.json()["id"]


def board(san):
    b=chess.Board()
    for m in san.split(): b.push_san(m)
    return b


def game(pgn, day=1, result="1-0"):
    g=chess.pgn.read_game(io.StringIO(f'[White "Student"]\n[Black "Coach"]\n[Date "2026.01.{day:02d}"]\n[Result "{result}"]\n[TimeControl "600"]\n\n'+pgn+" "+result))
    assert not g.errors
    with db() as conn:
        return store_game(conn,g,{},return_id=True)


def review(conn, gid, ply, accuracy=90, cp_before=0, cp=0):
    conn.execute("""INSERT INTO reviews(game_id,ply,cp_before,cp,pv,loss,accuracy,strict_accuracy,label,motifs)
        VALUES(?,?,?,?,'[]',0,?,?,'Точно','[]')""",(gid,ply,cp_before,cp,accuracy,accuracy))


def test_transpositions_share_node_note_and_fsrs(client):
    from app.services.training import record_progress
    first=study(client,"1. d4 Nf6 2. c4 g6 3. Nc3 {Общая заметка} *")
    second=study(client,"1. c4 g6 2. d4 Nf6 3. Nc3 *")
    fen=board("d4 Nf6 c4 g6").fen()
    key=oi.position_key(board("d4 Nf6 c4 g6"))
    assert key==oi.position_key(board("c4 g6 d4 Nf6"))
    with db() as conn:
        assert conn.execute("SELECT count(*) FROM opening_graph_nodes WHERE side='white' AND pos_key=?",(key,)).fetchone()[0]==1
        card=conn.execute("SELECT id FROM repertoire_cards WHERE side='white' AND position_key=?",(key,)).fetchone()[0]
    record_progress("repertoire",card,True)
    node=oi.graph_node("white",fen)
    assert len(node["transposition_parents"])==2
    assert len(node["paths"])==2
    tree=client.get(f"/api/studies/{first}").json()["tree"]
    for _ in range(4): tree=tree["children"][0]
    assert tree["transpositions"]==2
    assert node["edges"][0]["comment"]=="Общая заметка"
    assert node["edges"][0]["fsrs_card"] and node["edges"][0]["due"]
    assert node["fsrs_card"]==node["edges"][0]["fsrs_card"]
    passport={k:[] for k in oi.PLAN_FIELDS}
    passport["pawn_structure"]="Пешечный центр"
    passport["white_plans"]=["Развить коня c3"]
    passport["black_plans"]=["Подготовить e5"]
    assert client.patch(f'/api/openings/nodes/{node["id"]}',json={"passport":passport}).status_code==200
    assert oi.graph_node("white",board("c4 g6 d4 Nf6").fen())["passport"]==passport
    eid=node["edges"][0]["id"]
    assert client.patch(f"/api/openings/edges/{eid}",json={"comment":"Общая правка","stop_rule":"Не при шахе"}).status_code==200
    for key in (first,second):
        assert "Общая правка" in client.get(f"/api/studies/{key}").json()["pgn"]
    assert oi.graph_node("white",fen)["edges"][0]["fsrs_card"]==node["fsrs_card"]


def test_migrate_existing_repertoire_and_idempotence(client):
    with db() as conn:
        conn.execute("INSERT INTO studies(title,kind,side,pgn) VALUES('Старая','repertoire','black','1. e4 c5 *')")
        for table in ("opening_plan_sessions","opening_graph_sources","opening_graph_edges","opening_graph_nodes"):
            conn.execute("DROP TABLE "+table)
        conn.execute("PRAGMA user_version=17")
    migrate()
    node=oi.graph_node("black",board("e4").fen())
    assert node and node["edges"][0]["move_uci"]=="c7c5"
    migrate()
    assert oi.graph_node("black",board("e4").fen())["id"]==node["id"]
    with db() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0]==18
    with library_db() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0]==5
        assert conn.execute("SELECT count(*) FROM opening_catalog").fetchone()[0]==20


def test_accuracy_by_phase_and_coverage(client):
    line="1. e4 c5 2. Nf3 Nc6 3. d4 cxd4 4. Nxd4 g6 5. c4 Bg7 6. Be3 Nf6 7. Nc3 O-O 8. Be2 d6 9. O-O Bd7 10. Qd2 Rc8 11. Rac1 Ne5 12. b3 a6 13. f3 Re8"
    gid=game(line)
    study(client,"1. e4 c5 2. Nf3 Nc6 3. d4 cxd4 *")
    with db() as conn:
        review(conn,gid,1,95)
        review(conn,gid,25,40)
    p=oi.passports("white",username="Student")[0]
    assert p["family"]=="Сицилианская защита"
    assert p["opening_accuracy"]==95 and p["middlegame_accuracy"]==40
    assert p["opening_samples"]==p["middlegame_samples"]==1
    assert p["repertoire_coverage_pct"]==100 and p["avg_exit_fullmove"]==4
    assert p["score_pct"]==100


def test_gap_priority_real_frequency_and_loss(client):
    study(client,"1. e4 *")
    for day in range(1,5):
        line=("1. e4 c5 2. Nf3 Nc6 3. d4 cxd4 4. Nxd4 g6 5. Nc3 Bg7 6. Be3 Nf6" if day<4
              else "1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 5. O-O Be7 6. Re1 b5")
        gid=game(line,day,result="0-1")
        with db() as conn:
            review(conn,gid,2,90,0,0)
            review(conn,gid,11,70,0,-200 if day<4 else -30)
    gaps=oi.gaps("white",username="Student")
    assert [g["move_uci"] for g in gaps]==["c7c5","e7e5"]
    assert gaps[0]["frequency_pct"]==75 and gaps[0]["avg_eval_loss_after_exit_pawns"]==2
    assert gaps[0]["priority_score"]==150 and gaps[1]["priority_score"]==7.5
    node=gaps[0]["node_id"]
    add=client.post(f"/api/openings/nodes/{node}/branches",json={"move_uci":"c7c5"})
    assert add.status_code==200,add.text
    eid=add.json()["id"]
    assert client.post(f"/api/openings/edges/{eid}/delete").status_code==200
    assert oi.gaps("white",username="Student")[0]["missing"]


def test_seed_legal_and_plan_drills(client):
    seeds=oi.plan_seeds()
    assert len(seeds)==8
    with library_db() as conn:
        slugs={r[0] for r in conn.execute("SELECT slug FROM master_games")}
    for key,item in seeds.items():
        b=oi.board_from_line(item["start_moves_uci"])
        assert b.is_valid() and key==oi.position_key(b)
        assert item["passport"]["white_plans"] and item["passport"]["black_plans"]
        assert set(item["passport"]["sample_master_slugs"])<=slugs
        assert all(chess.Move.from_uci(m) in b.legal_moves for m in item["training_moves"])
    result=client.post("/api/openings/tabiyas/alapin?side=black")
    assert result.status_code==200,result.text
    nid=result.json()["node_id"]
    response=client.post(f"/api/openings/nodes/{nid}/generate-plan-drills")
    assert response.status_code==200,response.text
    task=response.json()
    assert "correct" not in task and "moves" not in task
    item=next(i for i in seeds.values() if i["slug"]=="alapin")
    answer={"plan":item["passport"]["black_plans"][0],"move_uci":"d7d5"}
    done=client.post(f'/api/openings/plan-sessions/{task["id"]}/finish',json=answer)
    assert done.status_code==200,done.text
    assert done.json()["correct_plan"] and done.json()["correct_move"]
    assert client.post(f'/api/openings/plan-sessions/{task["id"]}/finish',json=answer).status_code==400


def test_recommendations_use_axes_and_real_weaknesses(client, monkeypatch):
    from app.services import style_analysis,skill_graph
    from app.services.move_preferences import AXES
    target=next(i for i in oi.seed_items("opening_catalog") if i["slug"]=="scotch")
    monkeypatch.setattr(style_analysis,"profile",lambda *a,**k:{
        "dimensions":target["style_profile_json"],"axis_stats":{k:{"n":50} for k in AXES},"n_choice_points":50,
        "preference_vs_eff":{}})
    monkeypatch.setattr(skill_graph,"graph",lambda:{"categories":[{"children":[
        {"id":"strategy.piece_activity","name_ru":"Активность фигур","total_opportunities":50,"composite_score":25}
    ]}]})
    result=oi.recommendations("white",username="Student")
    assert result["style"][0]["slug"]=="scotch"
    assert result["style"][0]["score"]==100
    assert result["development"] and "Активность фигур" in result["development"][0]["explanation"]


def test_custom_passport_training_from_graph(client):
    study(client,"1. d4 Nf6 2. c4 g6 3. Nc3 *")
    node=oi.graph_node("white",board("d4 Nf6 c4 g6").fen())
    passport={k:[] for k in oi.PLAN_FIELDS}
    passport.update(pawn_structure="Гибкий центр",white_plans=["Развить коня c3"],black_plans=["Подготовить d6"])
    assert client.patch(f'/api/openings/nodes/{node["id"]}',json={"passport":passport}).status_code==200
    task=client.post(f'/api/openings/nodes/{node["id"]}/generate-plan-drills')
    assert task.status_code==200,task.text
    answer=client.post(f'/api/openings/plan-sessions/{task.json()["id"]}/finish',json={"plan":"Развить коня c3","move_uci":"b1c3"})
    assert answer.status_code==200,answer.text
    assert answer.json()["correct_plan"] and answer.json()["correct_move"]
