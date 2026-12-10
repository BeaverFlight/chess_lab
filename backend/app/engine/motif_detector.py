import chess


def detect(board, move):
    result = []
    if board.is_castling(move):
        result.append("Рокировка")
    if board.is_capture(move):
        result.append("Взятие")
        if (
            board.move_stack
            and board.peek().to_square == move.to_square
            and board.piece_at(move.to_square)
        ):
            prior = board.copy()
            last = prior.pop()
            if prior.is_capture(last):
                result.append("Размен")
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
    if after.is_check():
        result.append("Мат" if after.is_checkmate() else "Шах")
    return result


VALUES = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
    chess.KING: 100,
}


def value_at(board, square):
    return VALUES.get(board.piece_type_at(square), 0)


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
    rank = 0 if board.turn else 7
    if chess.square_rank(king) != rank:
        return False
    blockers = board.attacks(king) & board.pieces(chess.PAWN, board.turn)
    return any(chess.square_rank(p) != rank for p in blockers) and any(
        chess.square_rank(s) == rank and board.piece_type_at(s) in (chess.ROOK, chess.QUEEN)
        for s in board.checkers()
    )


def tactical_capture(board, move):
    if not board.is_capture(move):
        return False
    victim = value_at(board, move.to_square) or 1
    return victim >= value_at(board, move.from_square) or not board.attackers(
        not board.turn, move.to_square
    )


def causes(board, played, before, after, grade):
    """Attribute only motifs witnessed on a legal principal variation."""
    cpl, loss = grade["cpl_loss"], grade["loss"]
    allowed, missed = [], []
    best = chess.Move.from_uci(before["pv"][0]) if before["pv"] else None
    position = board.copy(stack=False)
    position.push(played)
    reply = chess.Move.from_uci(after["pv"][0]) if after["pv"] else None
    equal_trade = (
        board.is_capture(played)
        and value_at(board, played.from_square) == value_at(board, played.to_square)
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
    mate_before = (before["mate"] or 0) * sign
    their_mate = after["mate"] is not None and after["cp"] * sign < 0
    if their_mate:
        allowed.append("Допущенный мат")
        end = position.copy()
        for uci in after["pv"]:
            end.push_uci(uci)
        if back_rank_mate(end):
            allowed.append("Мат по последней горизонтали")
    if reply:
        target = reply.to_square
        if position.is_capture(reply) and value_at(position, target) >= 3:
            defenders = position.attackers(board.turn, target)
            if not defenders or (
                cpl >= 150
                and (
                    len(defenders) < len(position.attackers(not board.turn, target))
                    or value_at(position, reply.from_square) < value_at(position, target)
                )
            ):
                allowed.append("Висящая фигура")
        fork, pin, discovered = geometry(position, reply)
        allowed.extend(
            tag
            for present, tag in zip(
                (fork, pin, discovered), ("Допущенная вилка", "Допущенная связка", "Вскрытое нападение")
            )
            if present
        )
        attacks = position.attacks(played.to_square) & position.occupied_co[not board.turn]
        enemy_half = (chess.square_rank(played.to_square) >= 4) == board.turn
        if (
            cpl >= 150
            and (attacks or position.is_check() or (board.is_capture(played) and enemy_half))
            and (allowed or position.gives_check(reply) or tactical_capture(position, reply))
        ):
            allowed.append("Угроза после своей атаки")
    if best:
        if 1 <= mate_before <= 4 and (after["mate"] is None or after["cp"] * sign < 0):
            missed.append("Упущенный мат")
        if (
            cpl >= 150
            and before["cp"] * sign >= 250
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
        if tactical_capture(board, best) and (
            value_at(board, best.to_square) > value_at(board, best.from_square)
            or not board.attackers(not board.turn, best.to_square)
        ):
            missed.append("Выгодное взятие")
    return allowed, missed, bad
