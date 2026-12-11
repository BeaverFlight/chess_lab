import asyncio

import chess

from app.config import Settings
from app.db.database import db,library_db
from app.engine.maia_adapter import MaiaAdapter,parse_policy
from app.services.move_preferences import AXES,analyze_choice,is_choice_point,valid_lines
from app.services.practical_chess import comeback_flags,norm_factor,complexity_index
from app.services.style_analysis import aggregate,confidence


def sample():
    board=chess.Board()
    lines=[dict(cp=20,mate=None,pv=["e2e4","e7e5","g1f3","b8c6"]),
           dict(cp=0,mate=None,pv=["d2d4","d7d5","c2c4","e7e6"])]
    return board,lines


def test_choice_filter_and_actual():
    board,lines=sample()
    assert not is_choice_point(board,13,20,None,lines)
    assert is_choice_point(board,14,20,None,lines)
    assert not is_choice_point(board,14,401,None,lines)
    assert not is_choice_point(board,14,20,3,lines)
    forced=[lines[0],{**lines[1],"cp":-100}]
    assert not is_choice_point(board,14,20,None,forced)
    choice=analyze_choice(board,14,chess.Move.from_uci("e2e4"),20,None,lines,80)
    assert choice and choice["alt_count"]==2
    assert all(choice[key] is None or -1<=choice[key]<=1 for key in AXES)
    assert choice["move_effectiveness"]==80
    assert len(valid_lines(board,[lines[0],lines[0]]))==1
    assert complexity_index(board,lines,40,4) is not None


def test_preference_separate_from_accuracy():
    choices=[dict(**{k:.2 for k in AXES},macro_type="attack",move_effectiveness=45,opportunity={"attack":.2,"positional":.8}) for _ in range(40)]
    p=aggregate(choices)
    attack=p["preference_vs_eff"]["attack"]
    assert attack["preference_score"]>=85
    assert attack["effectiveness_score"]==45
    assert p["confidence"]=="medium"
    assert confidence(29)=="low" and confidence(100)=="high"
    assert aggregate([])["dimensions"][AXES[0]] is None


def test_rating_and_comeback():
    assert norm_factor(1500,1700,"Рапид")>norm_factor(1500,1300,"Рапид")
    assert norm_factor(1500,1500,"Пуля")<norm_factor(1500,1500,"Рапид")
    assert comeback_flags([-400,-200,-30])[:2]==(1,1)
    assert comeback_flags([-350,-30])[:2]==(0,0)
    assert comeback_flags([-400,-200])[:2]==(1,0)


def test_maia_fallback_and_policy(tmp_path):
    cfg=Settings(maia_engine_path=str(tmp_path/"missing"),maia_weights_path=str(tmp_path/"missing.pb.gz"))
    result=asyncio.run(MaiaAdapter(cfg).predict_human_moves(chess.Board()))
    assert not result["available"] and result["status"]=="fallback" and result["moves"]==[]
    parsed=parse_policy(chess.Board(),["e2e4 (123) N: 0 (V: 12%) (P: 35.00%)","d2d4 (45) (P: 20.00%)","a1a8 (P: 90%)"])
    assert parsed==[{"uci":"e2e4","probability":.35},{"uci":"d2d4","probability":.2}]


def test_migration_and_empty_profiles(client):
    with db() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0]==18
        for table in ("move_style_features","practical_game_metrics","style_snapshots"):
            assert conn.execute("SELECT count(*) FROM "+table).fetchone()[0]==0
    with library_db() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0]==5
        assert conn.execute("SELECT count(*) FROM master_style_baselines").fetchone()[0]==0
    p=client.get("/api/dna/profile")
    assert p.status_code==200 and p.json()["n_choice_points"]==0
    assert p.json()["needs_username"]
    assert client.get("/api/practical/profile").json()["complexity_index"] is None
    assert client.post("/api/dna/recompute").status_code==400


def test_black_perspective_and_mate_exclusion():
    board=chess.Board()
    board.push_san("e4")
    lines=[dict(cp=-20,mate=None,pv=["c7c5","g1f3"]),
           dict(cp=10,mate=None,pv=["e7e5","g1f3"])]
    assert valid_lines(board,lines)[0]["pv"][0]=="c7c5"
    assert analyze_choice(board,14,chess.Move.from_uci("c7c5"),-20,None,lines,90)
    assert not is_choice_point(board,14,-20,None,[{**lines[0],"mate":-3},lines[1]])


def test_normalized_pressure_changes_with_opponent_rating():
    import json
    from app.services.practical_chess import aggregate
    common=dict(created_critical_count=1,user_move_count=2,opp_blunders_after_pressure=1,
        pressure_opportunities=2,forced_response_rate=50,initiative_streak_max=0,defensive_resistance_acc=None,
        defensive_moves_count=0,was_losing=0,comeback_achieved=0,was_winning=0,conversion_clean=0,
        avg_position_complexity=None,details_json=json.dumps(dict(comparisons=2,forced=1,initiative=0,retained=0,
        complexity_n=0,examples=[],buckets={k:dict(n=0,sum=0) for k in ("-150..-249","-250..-349","-350..-450")})))
    weak=aggregate([{**common,"opp_elo_norm_factor":norm_factor(1500,1300,"Рапид")}])
    strong=aggregate([{**common,"opp_elo_norm_factor":norm_factor(1500,1700,"Рапид")}])
    assert weak["metrics"]["opponent_error_rate_norm"]<strong["metrics"]["opponent_error_rate_norm"]
    assert weak["metrics"]["comeback_rate"] is None


def test_recompute_incremental_and_refresh(client):
    import json
    import io
    import chess.pgn
    from app.config import save_settings
    from app.services.pgn_importer import store_game
    save_settings(Settings(username="Student"))
    game=chess.pgn.read_game(io.StringIO("""[White "Student"]
[Black "Coach"]
[Date "2026.10.02"]
[WhiteElo "1300"]
[BlackElo "1450"]
[TimeControl "600"]
[Result "1/2-1/2"]

1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 5. O-O Be7
6. Re1 b5 7. Bb3 d6 8. c3 O-O 9. h3 Nb8 10. d4 Nbd7 1/2-1/2
"""))
    assert game and not game.errors
    with db() as conn:
        gid=store_game(conn,game,{"rated":True},return_id=True)
        board=game.board()
        for ply,move in enumerate(game.mainline_moves(),1):
            lines=[]
            options=[move]+[m for m in board.legal_moves if m!=move][:1]
            for i,m in enumerate(options):
                child=board.copy()
                child.push(m)
                continuation=[m.uci()]
                if not child.is_game_over():
                    continuation.append(next(iter(child.legal_moves)).uci())
                lines.append(dict(cp=0,mate=None,pv=continuation,depth=16))
            conn.execute("""INSERT INTO reviews(game_id,ply,cp,cp_before,best,pv,loss,accuracy,label,motifs,top_lines)
                VALUES(?,?,?,?,?,?,?,?,?,?,?)""",(gid,ply,0,0,move.uci(),json.dumps(lines[0]["pv"]),0,100,"Точно","[]",json.dumps(lines)))
            board.push(move)
    first=client.post("/api/dna/recompute")
    assert first.status_code==200,first.text
    assert first.json()["recomputed"]==1
    profile=client.get("/api/dna/profile").json()
    assert profile["n_choice_points"]>0 and profile["n_games"]==1
    practical=client.get("/api/practical/profile").json()
    assert practical["n_games"]==1 and practical["complexity_n"]>0
    second=client.post("/api/dna/recompute").json()
    assert second["recomputed"]==0 and second["skipped"]==1
    with db() as conn:
        conn.execute("UPDATE reviews SET strict_accuracy=20 WHERE game_id=? AND ply=15",(gid,))
    assert client.post("/api/dna/recompute").json()["recomputed"]==1
    with db() as conn:
        assert conn.execute("SELECT count(*) FROM style_snapshots").fetchone()[0]>=2
        assert conn.execute("SELECT move_effectiveness FROM move_style_features WHERE game_id=? AND ply=15",(gid,)).fetchone()[0]==20


def test_rank_excludes_indistinguishable_options():
    from app.services.move_preferences import relative_rank
    assert relative_rank(.2,[.21,.19],.1)==(None,0)
    assert relative_rank(.2,[.05,.19],.1)==(1,1)
    assert relative_rank(.2,[.05,.4],.1)==(0,2)


def test_preference_uses_only_mixed_choices():
    base=dict(**{k:None for k in AXES},move_effectiveness=65)
    forced=[dict(base,macro_type="endgame",opportunity={"endgame":1}) for _ in range(100)]
    mixed=[dict(base,macro_type="attack",opportunity={"attack":.5,"positional":.5}) for _ in range(5)]
    profile=aggregate(forced+mixed)
    assert profile["preference_vs_eff"]["attack"]["preference_score"]==100
    assert profile["preference_vs_eff"]["attack"]["n_opportunities"]==5
    assert profile["preference_vs_eff"]["endgame"]["preference_score"] is None
    assert profile["axis_stats"][AXES[0]]["n"]==0


def test_master_catalog_and_checkpoint(client):
    from app.services.master_styles import catalog,checkpoint,persist,publish
    by_name,_=catalog()
    name=next(n for n in by_name if "Tal" in n)
    game=by_name[name][0]
    choice=dict(**{k:1 for k in AXES},game_id=game["id"],ply=15,macro_type="attack",move_effectiveness=70,opportunity={"attack":.5})
    persist(game,"test-key",[choice],1,1)
    record=checkpoint(game,"test-key")
    assert record["checked_positions"]==1
    assert checkpoint(game,"different-key") is None
    publish(name,[record],16,3)
    status=client.get("/api/dna/masters").json()
    tal=next(x for x in status["masters"] if x["name"]==name)
    assert tal["analyzed_games"]==1 and tal["available_games"]>=1
    assert client.post("/api/dna/masters/start",json={"names":["unknown"]}).status_code==400
