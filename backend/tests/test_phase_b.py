import json

import chess

from app.db.database import db
from app.engine.motif_detector import causes, critical_gap_cp, see
from app.services.game_metrics import loss_autopsy
from app.services.pawn_structures import classify_pawn_structure
from conftest import PGN


def audit(fen, played, best, reply):
    board = chess.Board(fen)
    move = board.parse_san(played)
    after = board.copy(stack=False)
    after.push(move)
    return causes(
        board,
        move,
        {"pv": [board.parse_san(best).uci()], "cp": 200, "mate": None, "top_lines": []},
        {"pv": [after.parse_san(reply).uci()], "cp": -250, "mate": None},
        {"cpl_loss": 450, "loss": 20, "critical_gap_cp": 200},
    )


def test_see_rejects_rook_for_bishop_and_forced_queen_sacrifice():
    bishop = chess.Board("4k3/8/8/8/2b5/8/8/4KR2 b - - 0 19")
    capture = bishop.parse_san("Bxf1")
    assert see(bishop, capture) == 170
    allowed, _, _ = audit(bishop.fen(), "Bxf1", "Kd7", "Kxf1")
    assert "Висящая фигура" not in allowed

    queen = chess.Board("4kr2/5p2/8/3Q4/8/8/8/4K3 w - - 0 18")
    capture = queen.parse_san("Qxf7+")
    assert see(queen, capture) == -800
    allowed, _, _ = audit(queen.fen(), "Qxf7+", "Qd6", "Rxf7")
    assert "Висящая фигура" not in allowed


def test_see_detects_real_hanging_bishop():
    board = chess.Board("4k3/8/8/2b5/8/8/8/4R1K1 b - - 0 28")
    after = board.copy(stack=False)
    after.push_san("Be3")
    reply = after.parse_san("Rxe3")
    assert see(after, reply) == 330
    allowed, _, _ = audit(board.fen(), "Be3", "Kf7", "Rxe3")
    assert "Висящая фигура" in allowed


def test_critical_gap_mate_and_single_move():
    assert critical_gap_cp({"top_lines": [{"cp": 100, "mate": None}, {"cp": -30, "mate": None}]}) == 130
    assert critical_gap_cp({"top_lines": [{"cp": 100000, "mate": 2}, {"cp": 40, "mate": None}]}) == 1000
    assert critical_gap_cp({"top_lines": [{"cp": 20, "mate": None}]}, 1) is None


def test_pawn_structures():
    french = chess.Board("rnbqkbnr/ppp2ppp/4p3/3pP3/3P4/8/PPP2PPP/RNBQKBNR b KQkq - 0 3")
    assert classify_pawn_structure(french) == "Французская цепь"
    kid = chess.Board("rnbqkb1r/ppp1pp1p/3p1np1/3Pp3/4P3/2N2N2/PPP2PPP/R1BQKB1R w KQkq - 0 7")
    assert classify_pawn_structure(kid) == "Староиндийский закрытый центр"
    iqp = chess.Board("4k3/ppp2ppp/8/3P4/8/8/PP3PPP/4K3 w - - 0 1")
    assert classify_pawn_structure(iqp) == "Изолированная ферзевая пешка (своя)"


def test_loss_autopsy_categories():
    game = {"result": "0-1", "termination": "resignation"}
    row = {"side": "white", "ply": 8, "cp_before": 0, "cp": -300, "loss": 30, "cpl_loss": 300, "clock": 100}
    assert loss_autopsy(game, [row], "white") == "opening_collapse"
    row.update(ply=30, cp=-30, cp_before=0, clock=10)
    assert loss_autopsy(game, [row], "white") == "time_loss"
    row.update(cp=-100, clock=100, loss=20, cpl_loss=300)
    game["termination"] = ""
    assert loss_autopsy(game, [row], "white") == "single_blunder"


def fill_reviews():
    with db() as conn:
        for ply in range(1, 5):
            conn.execute(
                """INSERT INTO reviews(game_id,ply,cp,mate,best,pv,loss,accuracy,label,motifs,
                cp_before,strict_accuracy,cpl_loss,is_top1,is_competitive,top_lines,critical_gap_cp,
                allowed_motifs,missed_motifs,refutation_pv)
                VALUES(1,?,0,NULL,'e2e4','["e2e4"]',?,50,?, '[]',100,75,120,0,1,'[]',?, '["Висящая фигура"]','["Тихий ход"]','[]')""",
                (ply, 20 if ply == 1 else 0, "Зевок" if ply == 1 else "Точно", 200 if ply == 1 else 20),
            )
        conn.execute("UPDATE games SET reviewed=1 WHERE id=1")


def test_phase_b_endpoints_and_ai_export(client):
    config = client.get("/api/settings").json()
    client.put("/api/settings", json={**config, "username": "Student"})
    client.post("/api/games/import", json={"pgn": PGN})
    fill_reviews()

    overview = client.get("/api/analytics/overview?min_moves=0").json()
    assert overview["games"] == 1 and len(overview["radar"]) == 8
    assert overview["critical_accuracy"] == 75 and overview["calm_accuracy"] == 75
    assert overview["growth_levers"][0]["impact"] > 0

    comparison = client.get("/api/analytics/compare?window_a=90&window_b=30&min_moves=0").json()
    assert comparison["small_sample"] and len(comparison["metrics"]) == 8

    heatmap = client.get("/api/analytics/heatmaps?mode=blunders&side=white&min_moves=0").json()
    f2 = next(c for c in heatmap["cells"] if c["square"] == "f2")
    assert f2["count"] == 1
    assert f2["examples"][0]["uci"] == "f2f3"
    assert f2["examples"][0]["best"] == "e2e4"

    explorer = client.get("/api/analytics/opening-explorer?side=white&min_moves=0").json()
    assert explorer["moves"][0]["san"] == "f3" and explorer["moves"][0]["games"] == 1

    assert client.get("/api/analytics/structures?min_moves=0").status_code == 200
    deep = client.get("/api/analytics/deep-patterns?min_moves=0").json()
    assert deep["allowed_motifs"] and deep["missed_motifs"]
    assert deep["allowed_motifs"][0]["examples"][0]["best_san"]
    assert len(deep["time_scatter"]) == 1 and deep["rolling_trend"]

    response = client.post("/api/analytics/recompute", json={})
    assert response.status_code == 200 and response.json()["reviews"] == 4
    game = client.get("/api/games/1").json()
    assert game["castling_type"] == "none" and game["pawn_structure"]
    assert game["moves"][0]["user_comment"] == ""

    context = client.get("/api/coach/context/analytics?min_moves=0")
    assert context.status_code == 200 and '"phase_b"' in context.text
    assert '"opening_explorer"' in context.text and '"period_compare"' in context.text


def test_knight_heatmap_and_opening_eval_on_short_game(client):
    client.post("/api/games/import", json={"pgn":"1. Nf3 d5 *"}).raise_for_status()
    fill_one = """INSERT INTO reviews(game_id,ply,cp,best,pv,loss,accuracy,label,motifs,cp_before,strict_accuracy)
                  VALUES(1,1,17,'g1f3','["g1f3"]',0,100,'Точно','[]',0,100)"""
    with db() as conn:
        conn.execute(fill_one)
    grid = client.get("/api/analytics/heatmaps?side=white&mode=knight&min_moves=0").json()
    assert next(c for c in grid["cells"] if c["square"]=="g1")["count"]==1
    explorer = client.get("/api/analytics/opening-explorer?side=white&min_moves=0").json()
    assert explorer["moves"][0]["avg_eval_move10"] is None


def test_repeated_blunders_are_not_labeled_positional():
    game={"result":"0-1","termination":""}
    row={"side":"white","ply":43,"cp_before":0,"cp":-350,"loss":30,"cpl_loss":350,"clock":90}
    assert loss_autopsy(game,[row]*3,"white") is None
