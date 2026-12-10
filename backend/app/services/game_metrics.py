"""Derived Phase B game metrics; updates no user-authored annotations."""

import asyncio
import json
import math

import chess

from app.db.database import db, rows
from app.engine.motif_detector import causes, critical_gap_cp
from app.services.pawn_structures import classify_pawn_structure


def player_side(game, username=""):
    white = (game["white"] or "").casefold() == (username or "").casefold()
    if not username:
        return "white"
    return "white" if white else "black"


def _swing(before, after, side):
    sign = 1 if side == "white" else -1
    return (after - before) * sign


def loss_autopsy(game, records, side):
    result = game["result"]
    lost = result == ("0-1" if side == "white" else "1-0")
    if not lost:
        return None
    own = [r for r in records if r["side"] == side]
    if not own:
        return "positional_outplay"
    opening_loss = sum(r["loss"] for r in own if r["phase"] == "Дебют")
    if opening_loss >= 30:
        return "opening_collapse"
    if any(r["clock"] is not None and r["clock"] < 20 and r["loss"] >= 15 for r in own):
        return "time_loss"
    if any(r["cpl_loss"] >= 250 and (r["cp_before"] or 0) * (1 if side == "white" else -1) >= 300 for r in own):
        return "blown_win"
    termination = (game["termination"] or "").lower()
    if "resign" in termination or "сдал" in termination:
        return "early_resign"
    decisive = [r for r in own if r["loss"] >= 20]
    if len(decisive) == 1 and sum(r["loss"] for r in own if r is not decisive[0]) < 20:
        return "single_blunder"
    return "positional_outplay"


def derived_game(conn, game_id, username=""):
    game = conn.execute("SELECT * FROM games WHERE id=?", (game_id,)).fetchone()
    if not game:
        return None
    game = dict(game)
    records = [dict(r) for r in conn.execute(
        """SELECT m.*,r.cp,r.mate,r.cp_before,r.mate_before,r.best,r.pv,r.top_lines,
           r.allowed_motifs,r.missed_motifs,r.is_bad_exchange,r.loss,r.cpl_loss,
           r.is_top1,r.refutation_pv,r.critical_gap_cp
           FROM moves m JOIN reviews r USING(game_id,ply)
           WHERE m.game_id=? ORDER BY m.ply""", (game_id,))]
    side = player_side(game, username)
    board = chess.Board(game["start_fen"])
    structures = []
    swings = []
    critical = 0
    castled_ply = None
    castling_type = "none"
    kingside = queenside = None
    for r in records:
        move = chess.Move.from_uci(r["uci"])
        if board.piece_type_at(move.from_square) == chess.KING:
            if board.turn == chess.WHITE and r["side"] == side:
                if move.to_square == chess.G1:
                    castled_ply, castling_type = r["ply"], "short"
                elif move.to_square == chess.C1:
                    castled_ply, castling_type = r["ply"], "long"
            elif board.turn == chess.BLACK and r["side"] == side:
                if move.to_square == chess.G8:
                    castled_ply, castling_type = r["ply"], "short"
                elif move.to_square == chess.C8:
                    castled_ply, castling_type = r["ply"], "long"
        if board.piece_type_at(move.from_square) == chess.KING:
            if move.to_square in (chess.G1, chess.C1):
                if board.turn == chess.WHITE:
                    kingside = move.to_square == chess.G1
            elif move.to_square in (chess.G8, chess.C8) and board.turn == chess.BLACK:
                queenside = move.to_square == chess.G8
        board.push(move)
        if 20 <= r["ply"] <= 40:
            structures.append(classify_pawn_structure(board, side))
        gap = r["critical_gap_cp"]
        if gap is None:
            gap = critical_gap_cp({"top_lines": json.loads(r["top_lines"] or "[]")})
        if gap is not None and gap >= 120 and r["side"] == side:
            critical += 1
        if r["cp_before"] is not None and r["cp"] is not None:
            swings.append(_swing(r["cp_before"], r["cp"], r["side"]))
    own = [r for r in records if r["side"] == side]
    sharp = sum(1 for r in own if (r["cp_before"] or 0) * (1 if side == "white" else -1) > 100 and r["cpl_loss"] >= 80)
    volatility = math.sqrt(sum(v * v for v in swings) / len(swings)) if swings else 0
    character = "Тактическая / Острая" if sharp >= 2 or volatility >= 180 else "Позиционная / Спокойная"
    opposite = int(kingside is not None and queenside is not None and kingside != queenside)
    pawn_structure = max(set(structures), key=structures.count) if structures else "Нестандартная / Прочее"
    elo_diff = (game["white_elo"] or 0) - (game["black_elo"] or 0)
    if side == "black":
        elo_diff = -elo_diff
    values = (pawn_structure, castled_ply, castling_type, opposite, round(volatility, 1),
              character, sharp / len(own) if own else 0, elo_diff,
              loss_autopsy(game, records, side), game_id)
    conn.execute(
        """UPDATE games SET pawn_structure=?,user_castled_ply=?,castling_type=?,
           opposite_castling=?,game_volatility=?,game_character=?,sharpness=?,
           elo_diff=?,loss_autopsy_category=? WHERE id=?""", values)
    # Recompute only derived classifications. comments, psych tags, annotations,
    # coach patches and all engine scores remain untouched.
    board = chess.Board(game["start_fen"])
    for r in records:
        move = chess.Move.from_uci(r["uci"])
        before = {"cp": r["cp_before"], "mate": r["mate_before"],
                  "pv": json.loads(r["pv"] or "[]"), "top_lines": json.loads(r["top_lines"] or "[]")}
        following = board.copy(stack=False)
        following.push(move)
        after = {"cp": r["cp"], "mate": r["mate"], "pv": json.loads(r["refutation_pv"] or "[]")}
        allowed, missed, bad = causes(board, move, before, after, {
            "cpl_loss": r["cpl_loss"], "loss": r["loss"],
            "critical_gap_cp": r["critical_gap_cp"] if r["critical_gap_cp"] is not None else critical_gap_cp(before),
        })
        conn.execute("UPDATE reviews SET allowed_motifs=?,missed_motifs=?,is_bad_exchange=? WHERE game_id=? AND ply=?",
                     (json.dumps(allowed), json.dumps(missed), int(bad), game_id, r["ply"]))
        board.push(move)
    return {"game_id": game_id, "moves": len(records), "pawn_structure": pawn_structure}


def recompute_saved(username=""):
    results = []
    with db() as conn:
        ids = [r[0] for r in conn.execute("SELECT id FROM games WHERE reviewed=1 ORDER BY id")]
        for game_id in ids:
            result = derived_game(conn, game_id, username)
            if result:
                results.append(result)
    return {"games": len(results), "moves": sum(r["moves"] for r in results), "results": results}


async def backfill_gaps(username=""):
    """Optional MultiPV=2 backfill for legacy positions only."""
    from app.config import settings
    from app.engine.uci_manager import UciEngine

    config = settings()
    pending = rows("SELECT m.* FROM moves m JOIN reviews r USING(game_id,ply) WHERE r.critical_gap_cp IS NULL AND r.pv!='[]' ORDER BY m.game_id,m.ply")
    if not pending:
        return {"positions": 0}
    count = 0
    async with UciEngine.open(config.engine_path, min(config.threads, 2), config.hash_mb) as engine:
        for r in pending:
            board = chess.Board(r["fen"])
            legal = board.legal_moves.count()
            result = await engine.evaluate(board, config.quick_depth, 2,
                                           time_limit=getattr(config, "position_time_limit", 0))
            with db() as conn:
                conn.execute("UPDATE reviews SET critical_gap_cp=?,top_lines=? WHERE game_id=? AND ply=?",
                             (critical_gap_cp(result, legal), json.dumps(result["top_lines"]), r["game_id"], r["ply"]))
            count += 1
    return {"positions": count}


async def recompute(username="", backfill_multipv=False):
    backfill = await backfill_gaps(username) if backfill_multipv else {"positions": 0}
    return {**recompute_saved(username), "backfill": backfill}
