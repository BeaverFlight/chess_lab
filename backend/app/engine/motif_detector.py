import chess


PIECE_VALUES = {
    chess.PAWN: 100,
    chess.KNIGHT: 320,
    chess.BISHOP: 330,
    chess.ROOK: 500,
    chess.QUEEN: 900,
    chess.KING: 20000,
}
VALUES = {piece: value // 100 for piece, value in PIECE_VALUES.items()}
VALUES[chess.KING] = 100


def value_at(board, square):
    return VALUES.get(board.piece_type_at(square), 0)


def _capture_value(board, move):
    if board.is_en_passant(move):
        captured = chess.PAWN
    else:
        captured = board.piece_type_at(move.to_square)
    value = PIECE_VALUES.get(captured, 0)
    if move.promotion:
        value += PIECE_VALUES[move.promotion] - PIECE_VALUES[chess.PAWN]
    return value


def see(board: chess.Board, move: chess.Move) -> int:
    """Static exchange evaluation from the initial mover's point of view.

    Every recapture is selected from ``legal_moves``. A pinned defender therefore
    cannot manufacture a recapture, and removing an attacker reveals x-rays for
    the following iterations without maintaining a second, error-prone pin model.
    """
    if move not in board.legal_moves or not board.is_capture(move):
        return 0
    sim = board.copy(stack=False)
    target = move.to_square
    gains = [_capture_value(sim, move)]
    sim.push(move)
    while True:
        candidates = [
            m for m in sim.legal_moves if m.to_square == target and sim.is_capture(m)
        ]
        if not candidates:
            break
        recapture = min(
            candidates,
            key=lambda m: (
                PIECE_VALUES.get(sim.piece_type_at(m.from_square), 0),
                -int(m.promotion or 0),
                m.uci(),
            ),
        )
        gains.append(_capture_value(sim, recapture))
        sim.push(recapture)
    for i in range(len(gains) - 2, 0, -1):
        gains[i] = max(0, gains[i] - gains[i + 1])
    return gains[0] - (gains[1] if len(gains) > 1 else 0)


def detect(board, move):
    """Retain only descriptive events useful on the game review screen."""
    result = []
    if move.promotion:
        result.append("Превращение")
    after = board.copy(stack=False)
    after.push(move)
    targets = [after.piece_at(s) for s in after.attacks(move.to_square)]
    if (
        sum(
            bool(p and p.color == after.turn and p.piece_type in (chess.KING, chess.QUEEN, chess.ROOK))
            for p in targets
        )
        >= 2
    ):
        result.append("Вилка")
    if any(
        after.is_pinned(after.turn, s) and not board.is_pinned(after.turn, s)
        for s in chess.scan_forward(after.occupied_co[after.turn])
    ):
        result.append("Связка")
    if after.is_checkmate():
        result.append("Мат")
    return result


def geometry(board, move):
    color = board.turn
    following = board.copy(stack=False)
    following.push(move)
    targets = following.attacks(move.to_square) & following.occupied_co[not color]
    fork = sum(value_at(following, s) >= 3 for s in targets) >= 2
    pin = any(
        following.is_pinned(not color, s) and not board.is_pinned(not color, s)
        for s in chess.scan_forward(following.occupied_co[not color])
    )
    discovered = False
    for p in (chess.ROOK, chess.BISHOP, chess.QUEEN):
        for s in following.pieces(p, color) & board.pieces(p, color):
            exposed = following.attacks(s) - board.attacks(s)
            if any(
                following.color_at(t) == (not color) and value_at(following, t) >= 5 for t in exposed
            ):
                discovered = True
    return fork, pin, discovered


def back_rank_mate(board):
    if not board.is_checkmate():
        return False
    king = board.king(board.turn)
    home_rank = 0 if board.turn else 7
    if king is None or chess.square_rank(king) != home_rank:
        return False
    pawn_rank = 1 if board.turn else 6
    shield = sum(
        chess.square_rank(s) == pawn_rank
        for s in board.pieces(chess.PAWN, board.turn)
        if abs(chess.square_file(s) - chess.square_file(king)) <= 1
    )
    return shield >= 2 and any(
        board.piece_type_at(s) in (chess.ROOK, chess.QUEEN) for s in board.checkers()
    )


def tactical_capture(board, move):
    return board.is_capture(move) and see(board, move) >= 200


def _equal_capture(board, move):
    if not board.is_capture(move):
        return False
    mover = PIECE_VALUES.get(board.piece_type_at(move.from_square), 0)
    victim = PIECE_VALUES.get(
        chess.PAWN if board.is_en_passant(move) else board.piece_type_at(move.to_square), 0
    )
    return abs(victim - mover) <= 50


def _captures_defender(board, move):
    if not board.is_capture(move):
        return False
    victim = move.to_square
    if board.is_en_passant(move):
        return False
    following = board.copy(stack=False)
    following.push(move)
    # The captured piece defended a more valuable colleague which can now be taken.
    for reply in following.legal_moves:
        if not following.is_capture(reply):
            continue
        target = reply.to_square
        if PIECE_VALUES.get(following.piece_type_at(target), 0) < 500:
            continue
        if board.attackers(not board.turn, target) and victim in board.attackers(not board.turn, target):
            return True
    return False


def causes(board, played, before, after, grade):
    """Attribute only motifs witnessed on a legal principal variation."""
    cpl, loss = grade["cpl_loss"], grade["loss"]
    allowed, missed = [], []
    best = chess.Move.from_uci(before["pv"][0]) if before["pv"] else None
    position = board.copy(stack=False)
    position.push(played)
    reply = chess.Move.from_uci(after["pv"][0]) if after["pv"] else None
    equal_trade = bool(
        _equal_capture(board, played)
        and reply
        and reply.to_square == played.to_square
        and position.is_capture(reply)
    )
    bad = bool(best != played and equal_trade and (cpl >= 70 or loss >= 6))
    if bad:
        allowed.append("Плохой размен")
    if best == played or (cpl < 100 and loss < 5):
        return allowed, missed, bad

    sign = 1 if board.turn else -1
    mate_before = (before.get("mate") or 0) * sign
    their_mate = after.get("mate") is not None and after["cp"] * sign < 0
    if their_mate:
        allowed.append("Допущенный мат")
        end = position.copy()
        for uci in after["pv"]:
            move = chess.Move.from_uci(uci)
            if move not in end.legal_moves:
                break
            end.push(move)
        if back_rank_mate(end):
            allowed.append("Мат по последней горизонтали")

    profitable_capture = False
    if board.is_capture(played):
        mover = PIECE_VALUES.get(board.piece_type_at(played.from_square), 0)
        victim = PIECE_VALUES.get(
            chess.PAWN if board.is_en_passant(played) else board.piece_type_at(played.to_square), 0
        )
        profitable_capture = victim >= mover

    if reply:
        target = reply.to_square
        captured_type = (
            chess.PAWN if position.is_en_passant(reply) else position.piece_type_at(target)
        )
        if (
            cpl >= 150
            and loss >= 8
            and position.is_capture(reply)
            and captured_type not in (None, chess.PAWN)
            and see(position, reply) >= 200
            and not profitable_capture
            and not (board.is_capture(played) and see(board, played) < 0)
        ):
            allowed.append("Висящая фигура")
        fork, pin, discovered = geometry(position, reply)
        allowed.extend(
            tag
            for present, tag in zip(
                (fork, pin), ("Допущенная вилка", "Допущенная связка")
            )
            if present
        )
        if discovered:
            # The short spelling remains as a compatibility alias for Phase A exports.
            allowed.extend(("Допущенное вскрытое нападение", "Вскрытое нападение"))
        attacks = position.attacks(played.to_square) & position.occupied_co[not board.turn]
        enemy_half = (chess.square_rank(played.to_square) >= 4) == board.turn
        if (
            cpl >= 150
            and (attacks or position.is_check() or (enemy_half and board.piece_type_at(played.from_square) != chess.PAWN))
            and (
                their_mate
                or fork
                or discovered
                or position.gives_check(reply)
                or tactical_capture(position, reply)
            )
        ):
            allowed.append("Угроза после своей атаки")

    if best:
        if 1 <= mate_before <= 4 and (after.get("mate") is None or after["cp"] * sign < 0):
            missed.append("Упущенный мат")
        # Missing legacy reviews did not store the gap. Direct callers from Phase A
        # retain the old threshold; recomputation explicitly supplies zero for NULL.
        critical_gap = grade.get("critical_gap_cp", 120)
        if (
            cpl >= 180
            and loss >= 12
            and critical_gap is not None
            and critical_gap >= 120
            and not (board.gives_check(best) or board.is_capture(best) or best.promotion)
        ):
            missed.append("Тихий ход")
        if loss >= 15 and before["cp"] * sign >= -100 and after["cp"] * sign < -100:
            passed = board.copy(stack=False)
            passed.push(chess.Move.null())
            if board.is_check() or (
                reply
                and reply in passed.legal_moves
                and (passed.gives_check(reply) or tactical_capture(passed, reply))
            ):
                missed.append("Защитный ход")
        shapes = geometry(board, best)
        missed.extend(
            tag
            for present, tag in zip(
                shapes, ("Упущенная вилка", "Упущенная связка", "Упущенное вскрытое нападение")
            )
            if present
        )
        if tactical_capture(board, best):
            missed.append("Выгодное взятие")
        if _captures_defender(board, best):
            missed.append("Уничтожение защитника")
    return list(dict.fromkeys(allowed)), list(dict.fromkeys(missed)), bad


def critical_gap_cp(before, legal_moves=None):
    lines = before.get("top_lines") or []
    if legal_moves == 1 or len(lines) < 2:
        return None
    first, second = lines[0], lines[1]
    if (first.get("mate") is None) != (second.get("mate") is None):
        return 1000
    return abs((first.get("cp") or 0) - (second.get("cp") or 0))
