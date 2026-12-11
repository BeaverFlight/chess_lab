"""Every bundled position and solution is checked with python-chess."""

import json
from collections import Counter
from pathlib import Path

import chess
import pytest

SEEDS = Path(__file__).resolve().parents[1] / "seeds"
THEMES = [
    "hangingPiece",
    "defensiveMove",
    "quietMove",
    "discoveredAttack",
    "fork",
    "pin",
    "backRankMate",
    "mateIn2",
    "mateIn3",
    "endgame",
    "capturingDefender",
    "intermezzo",
]


def seed(name):
    return json.loads((SEEDS / f"{name}.json").read_text("utf-8"))["items"]


def push_line(board, line):
    for uci in line:
        move = chess.Move.from_uci(uci)
        assert move in board.legal_moves, f"Illegal move {uci} at {board.fen()}"
        board.push(move)


def test_starter_puzzles():
    items = seed("starter_puzzles")
    assert len(items) == 300
    assert len({item["external_id"] for item in items}) == 300
    counts = Counter()
    bands = Counter()
    for item in items:
        board = chess.Board(item["fen"])
        assert board.is_valid() and not board.is_game_over()
        assert 900 <= item["rating"] <= 1750
        assert len(item["themes"]) == 1 and item["themes"][0] in THEMES
        theme = item["themes"][0]
        counts[theme] += 1
        bands[(theme, min(4, (item["rating"] - 900) // 170))] += 1
        push_line(board, item["line_uci"])
        assert item["source"] == "starter" and item["prompt"] and item["explanation"]
    assert counts == Counter({theme: 25 for theme in THEMES})
    assert all(bands[(theme, band)] == 5 for theme in THEMES for band in range(5))


def test_endgames():
    items = seed("endgame_gym")
    assert len(items) == 32
    assert len({item["category"] for item in items}) == 5
    for item in items:
        board = chess.Board(item["fen"])
        assert board.is_valid() and not board.is_game_over()
        assert board.turn == (item["side"] == "white")
        assert item["goal"] in {"win", "draw", "mate"}
        assert item["move_limit"] > 0 and item["hint"] and item["ideal_plan_md"]
        assert item["target_wins"] > 0


def test_exchanges():
    items = seed("exchange_drills")
    assert len(items) >= 30
    assert {item["should_exchange"] for item in items} == {0, 1}
    for item in items:
        board = chess.Board(item["fen"])
        assert board.is_valid() and board.turn == (item["side"] == "white")
        candidate = chess.Move.from_uci(item["candidate_move_uci"])
        assert candidate in board.legal_moves and board.is_capture(candidate)
        assert board.san(candidate) == item["candidate_move_san"]
        assert item["best_moves_uci"]
        for uci in item["best_moves_uci"]:
            assert chess.Move.from_uci(uci) in board.legal_moves


def test_blunders():
    items = seed("blunder_drills")
    assert len(items) >= 30
    for item in items:
        board = chess.Board(item["fen"])
        assert board.is_valid() and board.turn == (item["side"] == "white")
        candidates = item["candidates_json"]
        assert len(candidates) == 3
        assert item["safe_move_uci"] in {c["uci"] for c in candidates}
        for candidate in candidates:
            move = chess.Move.from_uci(candidate["uci"])
            assert move in board.legal_moves
            position = board.copy(stack=False)
            position.push(move)
            push_line(position, candidate["refutation"][:3])


def test_prophylaxis():
    items = seed("prophylaxis_drills")
    assert len(items) >= 25
    for item in items:
        board = chess.Board(item["fen"])
        assert board.is_valid() and board.turn == (item["side"] == "white")
        null = board.copy(stack=False)
        null.push(chess.Move.null())
        threat = chess.Move.from_uci(item["threat_uci"])
        assert threat in null.legal_moves
        assert null.san(threat) == item["threat_san"]
        assert item["defense_moves_uci"]
        for uci in item["defense_moves_uci"]:
            assert chess.Move.from_uci(uci) in board.legal_moves


def test_bundled_opening_example():
    from app.services.ai_patcher import validated_game

    source = Path(__file__).resolve().parents[2] / "frontend/src/components/opening-example.json"
    game = validated_game(json.loads(source.read_text())["pgn"])
    assert len(list(game.mainline_moves())) == 10


def test_all_historical_games_and_stop_moves():
    from app.services.master_games import validate_seed
    games = seed("master_games")
    assert len(games) == len({g["pgn"] for g in games}) == 16
    assert sorted(Counter(g["collection"] for g in games).values()) == [4]*4
    for g in games:
        validate_seed(g)
        assert g["white"] and g["black"] and g["year"]
        assert all(s["question"] and s["hint"] and s["explanation"] for s in g["stops_json"])


def test_all_sparring_openings():
    templates = seed("sparring_tabiyas")
    assert len({p["fen"] for p in templates}) == 12
    for position in templates:
        board = chess.Board(position["fen"])
        assert board.is_valid() and not board.is_game_over()
        assert position["side"] in ("white","black")
        assert position["idea_md"] and position["stop_rules_json"]

def test_opening_passports_and_catalog():
    from app.services.opening_intelligence import plan_seeds, board_from_line
    from app.services.move_preferences import AXES
    assert len(plan_seeds()) == 8
    catalog = seed("opening_catalog")
    assert 18 <= len(catalog) <= 20
    assert len({item["slug"] for item in catalog}) == len(catalog)
    for item in catalog:
        assert board_from_line(item["start_moves_uci"]).is_valid()
        assert set(item["style_profile_json"]) == set(AXES)
        assert all(0 <= v <= 100 for v in item["style_profile_json"].values())
        assert item["target_skills_json"] and item["structures_json"] and item["description_ru"]
