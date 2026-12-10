"""Create specialised drills from the user's analysed games."""

import json

import chess

from app.db.database import db, library_db


def _insert(conn, table, slug, values):
    columns = list(values)
    cursor = conn.execute(
        f"INSERT OR IGNORE INTO {table}(slug,{','.join(columns)}) VALUES(?,{','.join('?' for _ in columns)})",
        (slug, *values.values()),
    )
    return cursor.rowcount == 1


def _forcing(board):
    return sorted(
        list(board.legal_moves),
        key=lambda move: (board.gives_check(move), board.is_capture(move)),
        reverse=True,
    )


def generate():
    with db() as personal:
        rows = [
            dict(row)
            for row in personal.execute(
                """SELECT m.game_id,m.ply,m.fen,m.side,m.uci,m.san,r.best,r.pv,r.top_lines,
                r.refutation_pv,r.allowed_motifs,r.is_bad_exchange,r.loss,r.cpl_loss
                FROM reviews r JOIN moves m USING(game_id,ply)
                WHERE r.best IS NOT NULL AND m.fen IS NOT NULL"""
            )
        ]
    counts = {"exchange": 0, "blunder": 0, "prophylaxis": 0}
    with library_db() as library:
        for row in rows:
            board = chess.Board(row["fen"])
            best = chess.Move.from_uci(row["best"])
            if best not in board.legal_moves:
                continue
            slug_base = f"game-{row['game_id']}-{row['ply']}"
            played = chess.Move.from_uci(row["uci"])
            if row["is_bad_exchange"] and played in board.legal_moves and board.is_capture(played):
                counts["exchange"] += int(
                    _insert(
                        library,
                        "exchange_drills",
                        "exchange-" + slug_base,
                        {
                            "fen": board.fen(),
                            "side": row["side"],
                            "candidate_move_uci": played.uci(),
                            "candidate_move_san": board.san(played),
                            "should_exchange": 0,
                            "best_moves_uci": json.dumps([best.uci()]),
                            "explanation_md": "Этот размен из вашей партии ухудшил позицию. Сравните его со сильнейшим ходом движка.",
                            "themes": json.dumps(["personal", "badExchange"], ensure_ascii=False),
                            "source": "personal",
                        },
                    )
                )
            if row["loss"] >= 5 or row["cpl_loss"] >= 70:
                top_lines = json.loads(row["top_lines"] or "[]")
                candidates = [{"uci": best.uci(), "san": board.san(best), "refutation": []}]
                if played in board.legal_moves and played != best:
                    candidates.append(
                        {
                            "uci": played.uci(),
                            "san": board.san(played),
                            "refutation": json.loads(row["refutation_pv"] or "[]")[:3],
                        }
                    )
                for line in top_lines:
                    pv = line.get("pv") or []
                    if pv and pv[0] not in {c["uci"] for c in candidates}:
                        move = chess.Move.from_uci(pv[0])
                        if move in board.legal_moves:
                            candidates.append(
                                {"uci": move.uci(), "san": board.san(move), "refutation": pv[1:4]}
                            )
                for move in _forcing(board):
                    if len(candidates) >= 3:
                        break
                    if move.uci() not in {c["uci"] for c in candidates}:
                        candidates.append(
                            {"uci": move.uci(), "san": board.san(move), "refutation": []}
                        )
                if len(candidates) == 3:
                    counts["blunder"] += int(
                        _insert(
                            library,
                            "blunder_drills",
                            "blunder-" + slug_base,
                            {
                                "fen": board.fen(),
                                "side": row["side"],
                                "candidates_json": json.dumps(candidates, ensure_ascii=False),
                                "safe_move_uci": best.uci(),
                                "trap_explanations_json": json.dumps(
                                    {
                                        c["uci"]: "Вариант из вашей партии: соперник получает форсированное продолжение."
                                        for c in candidates[1:]
                                    },
                                    ensure_ascii=False,
                                ),
                                "source": "personal",
                                "source_game_id": row["game_id"],
                            },
                        )
                    )
            if "Угроза после своей атаки" in (row["allowed_motifs"] or ""):
                null = board.copy(stack=False)
                null.push(chess.Move.null())
                refutation = json.loads(row["refutation_pv"] or "[]")
                threat = chess.Move.from_uci(refutation[0]) if refutation else None
                if threat not in null.legal_moves:
                    threat = next(iter(_forcing(null)), None)
                if threat:
                    counts["prophylaxis"] += int(
                        _insert(
                            library,
                            "prophylaxis_drills",
                            "prophylaxis-" + slug_base,
                            {
                                "fen": board.fen(),
                                "side": row["side"],
                                "threat_uci": threat.uci(),
                                "threat_san": null.san(threat),
                                "threat_explanation": "Угроза возникла после вашей атаки в разобранной партии. Найдите её заранее.",
                                "defense_moves_uci": json.dumps([best.uci()]),
                                "defense_explanation": "Лучший ход движка учитывает угрозу и не позволяет сопернику перехватить инициативу.",
                                "source": "personal",
                                "source_game_id": row["game_id"],
                            },
                        )
                    )
    return counts
