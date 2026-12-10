"""All positions shipped in the current endgame collection."""

import chess
import pytest
from app.services.sparring import GYM


@pytest.mark.parametrize(
    "title,fen,goal,limit,hint", GYM, ids=[item[0] for item in GYM]
)
def test_endgame_position(title, fen, goal, limit, hint):
    position = chess.Board(fen)
    assert position.is_valid() and not position.is_game_over()
    assert goal in {"win", "draw", "mate"} and limit > 0 and hint


def test_bundled_opening_example():
    import json
    from pathlib import Path

    from app.services.ai_patcher import validated_game

    source = (
        Path(__file__).resolve().parents[2]
        / "frontend/src/components/opening-example.json"
    )
    game = validated_game(json.loads(source.read_text())["pgn"])
    assert len(list(game.mainline_moves())) == 10
