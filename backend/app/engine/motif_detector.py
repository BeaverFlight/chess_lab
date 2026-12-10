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
