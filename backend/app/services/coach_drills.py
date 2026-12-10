"""Expose validated AI-created puzzles in the specialised Phase C trainers."""

import json

import chess

from app.db.database import db


def _forcing(board):
    return sorted(
        list(board.legal_moves),
        key=lambda move: (board.gives_check(move), board.is_capture(move)),
        reverse=True,
    )


def sync():
    with db() as personal:
        rows = [
            dict(row)
            for row in personal.execute(
                "SELECT * FROM puzzles WHERE source='coach' AND mode IN ('exchange','blunder_check','prophylaxis')"
            )
        ]
    with db() as library:
        for table in ("exchange_drills","blunder_drills","prophylaxis_drills"):
            library.execute(f"""DELETE FROM own_{table} WHERE source='coach' AND slug NOT IN
                (SELECT 'coach-' || replace(external_id,':','-') FROM puzzles WHERE source='coach')""")
        for row in rows:
            board = chess.Board(row["fen"])
            line = json.loads(row["line"])
            if not line:
                continue
            best = chess.Move.from_uci(line[0])
            if best not in board.legal_moves:
                continue
            slug = "coach-" + row["external_id"].replace(":", "-")
            if row["mode"] == "exchange":
                candidate = best if board.is_capture(best) else next(
                    (move for move in board.legal_moves if board.is_capture(move)), None
                )
                if not candidate:
                    continue
                library.execute(
                    """INSERT OR IGNORE INTO own_exchange_drills
                    (slug,fen,side,candidate_move_uci,candidate_move_san,should_exchange,best_moves_uci,explanation_md,themes,source)
                    VALUES(?,?,?,?,?,?,?,?,?,'coach')""",
                    (
                        slug,
                        board.fen(),
                        "white" if board.turn else "black",
                        candidate.uci(),
                        board.san(candidate),
                        int(candidate == best),
                        json.dumps([best.uci()]),
                        row["explanation"] or row["prompt"],
                        json.dumps(row["themes"].split(), ensure_ascii=False),
                        ),
                )
            elif row["mode"] == "blunder_check":
                candidates = [{"uci": best.uci(), "san": board.san(best), "refutation": line[1:4]}]
                for move in _forcing(board):
                    if move != best:
                        candidates.append({"uci": move.uci(), "san": board.san(move), "refutation": []})
                    if len(candidates) == 3:
                        break
                if len(candidates) < 3:
                    continue
                library.execute(
                    """INSERT OR IGNORE INTO own_blunder_drills
                    (slug,fen,side,candidates_json,safe_move_uci,trap_explanations_json,source,source_game_id)
                    VALUES(?,?,?,?,?,?,'coach',?)""",
                    (
                        slug,
                        board.fen(),
                        "white" if board.turn else "black",
                        json.dumps(candidates, ensure_ascii=False),
                        best.uci(),
                        json.dumps({c["uci"]: row["explanation"] or row["prompt"] for c in candidates[1:]}, ensure_ascii=False),
                        row["game_id"],
                    ),
                )
            else:
                null = board.copy(stack=False)
                null.push(chess.Move.null())
                threat = next(iter(_forcing(null)), None)
                if not threat:
                    continue
                library.execute(
                    """INSERT OR IGNORE INTO own_prophylaxis_drills
                    (slug,fen,side,threat_uci,threat_san,threat_explanation,defense_moves_uci,defense_explanation,source,source_game_id)
                    VALUES(?,?,?,?,?,?,?,?,'coach',?)""",
                    (
                        slug,
                        board.fen(),
                        "white" if board.turn else "black",
                        threat.uci(),
                        null.san(threat),
                        row["prompt"],
                        json.dumps([best.uci()]),
                        row["explanation"],
                        row["game_id"],
                    ),
                )
