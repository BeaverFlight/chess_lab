"""Derived game facts shared by Stockfish review and fast recomputation."""

import json
import math
from statistics import fmean

import chess

from app.db.database import db, rows
from app.engine.motif_detector import causes, critical_gap_cp, detect
from app.services.pawn_structures import OTHER, classify_pawn_structure


def _win_percent(cp):
    return 100 / (1 + math.exp(-0.00368208 * max(-10000, min(10000, cp))))


def player_side(game, username=""):
    if username and game["black"].casefold() == username.casefold():
        return "black"
    return "white"


def loss_autopsy(game, records, side):
    if (game["result"], side) not in {("0-1", "white"), ("1-0", "black")}:
        return None
    sign = 1 if side == "white" else -1
    own = [r for r in records if r["side"] == side and r["cp_before"] is not None]
    chances = [
        _win_percent(sign * r[key])
        for r in records
        if r["cp"] is not None
        for key in ("cp_before", "cp")
        if r[key] is not None
    ]
    peak = max(chances, default=0)
    for row in own:
        if row["ply"] <= 24:
            cp = sign * row["cp"]
            if cp <= -250 or _win_percent(cp) <= 20:
                return "opening_collapse"
    termination = (game["termination"] or "").casefold()
    time_loss = any(word in termination for word in ("time", "flag", "времен")) or any(
        r["loss"] >= 20 and r["clock"] is not None and r["clock"] < 30 for r in own
    )
    if time_loss:
        return "time_loss"
    if peak >= 80:
        return "blown_win"
    final_cp = next((sign * r["cp"] for r in reversed(records) if r["cp"] is not None), -10000)
    if "resign" in termination and (final_cp > -200 or _win_percent(final_cp) >= 25):
        return "early_resign"
    blunders = sum(r["loss"] >= 20 or r["cpl_loss"] >= 250 for r in own)
    if 1 <= blunders <= 2:
        return "single_blunder"
    return "positional_outplay"


def derived_game(conn, game_id, username=""):
    game = dict(conn.execute("SELECT * FROM games WHERE id=?", (game_id,)).fetchone())
    records = [
        dict(r)
        for r in conn.execute(
            """SELECT m.side,m.ply,m.uci,m.phase,m.clock,r.cp,r.cp_before,r.loss,r.cpl_loss
            FROM moves m LEFT JOIN reviews r USING(game_id,ply)
            WHERE m.game_id=? ORDER BY m.ply""",
            (game_id,),
        )
    ]
    moves = rows("SELECT uci,fen FROM moves WHERE game_id=? ORDER BY ply", (game_id,))
    side = player_side(game, username)
    wanted = side == "white"
    board = chess.Board(game["start_fen"])
    castling = {chess.WHITE: "none", chess.BLACK: "none"}
    castled_ply = None
    structure = OTHER
    for index, item in enumerate(moves, 1):
        move = chess.Move.from_uci(item["uci"])
        color = board.turn
        if board.is_castling(move):
            castling[color] = "short" if chess.square_file(move.to_square) == 6 else "long"
            if color == wanted:
                castled_ply = index
        board.push(move)
        if index == 20 or (len(moves) < 20 and index == 18):
            structure = classify_pawn_structure(board, side)
    own_elo = game["white_elo"] if side == "white" else game["black_elo"]
    opp_elo = game["black_elo"] if side == "white" else game["white_elo"]
    elo_diff = opp_elo - own_elo if own_elo is not None and opp_elo is not None else None
    swings = [
        abs(r["cp_before"] - r["cp"])
        for r in records
        if r["phase"] == "Миттельшпиль" and r["cp_before"] is not None and r["cp"] is not None
    ]
    volatility = round(fmean(swings), 1) if swings else None
    character = (
        ("Острая / тактическая" if volatility >= 80 else "Спокойная / позиционная")
        if volatility is not None
        else ""
    )
    sign = 1 if side == "white" else -1
    chances = [
        _win_percent(sign * r[key])
        for r in records
        for key in ("cp_before", "cp")
        if r[key] is not None
    ]
    peak, low = (max(chances), min(chances)) if chances else (None, None)
    lost = (game["result"], side) in {("0-1", "white"), ("1-0", "black")}
    blown = bool(peak is not None and peak >= 80 and not lost and game["result"] != "*") or bool(
        peak is not None and peak >= 80 and lost
    )
    values = {
        "pawn_structure": structure,
        "user_castled_ply": castled_ply,
        "castling_type": castling[wanted],
        "opposite_castling": int(castling[chess.WHITE] != "none" and castling[chess.BLACK] != "none" and castling[chess.WHITE] != castling[chess.BLACK]),
        "game_volatility": volatility,
        "game_character": character,
        "sharpness": volatility,
        "elo_diff": elo_diff,
        "loss_autopsy_category": loss_autopsy(game, records, side),
        "peak_win_pct": peak,
        "min_win_pct": low,
        "blown_win": int(blown and lost),
    }
    conn.execute(
        "UPDATE games SET " + ",".join(k + "=?" for k in values) + " WHERE id=?",
        (*values.values(), game_id),
    )
    return values


def recompute_saved(username=""):
    updated_games = updated_reviews = 0
    with db() as conn:
        game_ids = [r[0] for r in conn.execute("SELECT id FROM games")]
        for game_id in game_ids:
            game = conn.execute("SELECT start_fen FROM games WHERE id=?", (game_id,)).fetchone()
            board = chess.Board(game[0])
            for row in conn.execute(
                """SELECT m.*,r.cp,r.cp_before,r.mate,r.mate_before,r.pv,r.refutation_pv,
                r.top_lines,r.cpl_loss,r.loss,r.critical_gap_cp
                FROM moves m JOIN reviews r USING(game_id,ply)
                WHERE m.game_id=? ORDER BY m.ply""",
                (game_id,),
            ).fetchall():
                move = chess.Move.from_uci(row["uci"])
                before = {
                    "cp": row["cp_before"],
                    "mate": row["mate_before"],
                    "pv": json.loads(row["pv"] or "[]"),
                    "top_lines": json.loads(row["top_lines"] or "[]"),
                }
                after_board = board.copy(stack=False)
                after_board.push(move)
                after = {
                    "cp": row["cp"],
                    "mate": row["mate"],
                    "pv": json.loads(row["refutation_pv"] or "[]"),
                }
                grade = {
                    "cpl_loss": row["cpl_loss"],
                    "loss": row["loss"],
                    "critical_gap_cp": row["critical_gap_cp"] if row["critical_gap_cp"] is not None else 0,
                }
                allowed, missed, bad = causes(board, move, before, after, grade)
                conn.execute(
                    """UPDATE reviews SET allowed_motifs=?,missed_motifs=?,is_bad_exchange=?,motifs=?
                    WHERE game_id=? AND ply=?""",
                    (
                        json.dumps(allowed, ensure_ascii=False),
                        json.dumps(missed, ensure_ascii=False),
                        int(bad),
                        json.dumps(detect(board, move), ensure_ascii=False),
                        game_id,
                        row["ply"],
                    ),
                )
                updated_reviews += 1
                board.push(move)
            derived_game(conn, game_id, username)
            updated_games += 1
    return {"games": updated_games, "reviews": updated_reviews, "backfilled": 0}


async def backfill_gaps(username=""):
    from app.config import settings
    from app.engine.evaluator import cached
    from app.engine.uci_manager import UciEngine

    cfg = settings()
    filled = 0
    async with UciEngine.open(cfg.engine_path, cfg.threads, cfg.hash_mb) as engine:
        pending = rows(
            """SELECT m.game_id,m.ply,m.fen FROM moves m JOIN reviews r USING(game_id,ply)
            WHERE r.critical_gap_cp IS NULL ORDER BY m.game_id,m.ply"""
        )
        with db() as conn:
            for item in pending:
                board = chess.Board(item["fen"])
                result = await cached(
                    engine, board, cfg.quick_depth, 2, time_limit=cfg.position_time_limit
                )
                gap = critical_gap_cp(result, board.legal_moves.count())
                conn.execute(
                    "UPDATE reviews SET critical_gap_cp=?,top_lines=? WHERE game_id=? AND ply=?",
                    (gap, json.dumps(result["top_lines"]), item["game_id"], item["ply"]),
                )
                filled += int(gap is not None)
    return filled


async def recompute(username="", backfill_multipv=False):
    result = recompute_saved(username)
    if backfill_multipv:
        result["backfilled"] = await backfill_gaps(username)
        # Motifs depending on criticality are refreshed after the new lines arrive.
        result = {**recompute_saved(username), "backfilled": result["backfilled"]}
    return result
