"""Deterministic pawn-structure classification from real game positions."""

import chess


def classify_pawn_structure(board: chess.Board, side: str = "white") -> str:
    pawns = {color: set(board.pieces(chess.PAWN, color)) for color in chess.COLORS}
    white = pawns[chess.WHITE]
    black = pawns[chess.BLACK]
    files = {sq: chess.square_file(sq) for sq in chess.SQUARES}
    ranks = {sq: chess.square_rank(sq) for sq in chess.SQUARES}

    def has(color, file, rank):
        return chess.square(file, rank) in pawns[color]

    # Closed King's Indian chain: d6/e5 against d5/e4 and locked central files.
    if has(chess.WHITE, 3, 4) and has(chess.WHITE, 4, 3) and has(chess.BLACK, 3, 5) and has(chess.BLACK, 4, 4):
        return "Закрытый центр (КИЗ)"
    # French chain: White d4/e5, Black d5/e6 (or its mirrored residue).
    if ((has(chess.WHITE, 3, 3) and has(chess.WHITE, 4, 4) and has(chess.BLACK, 3, 4) and has(chess.BLACK, 4, 5)) or
            (has(chess.BLACK, 3, 4) and has(chess.BLACK, 4, 3) and has(chess.WHITE, 3, 3) and has(chess.WHITE, 4, 2))):
        return "Французская цепочка"
    # Carlsbad: c-pawns exchanged, White pawns on d4/e3 and Black on d5/e6.
    if not any(files[s] == 2 for s in white | black) and has(chess.WHITE, 3, 3) and has(chess.BLACK, 3, 4):
        return "Карлсбад"
    # Open Sicilian: White c-pawn gone, Black c-pawn advanced, White d-pawn gone.
    if not any(files[s] == 2 for s in white) and not any(files[s] == 3 for s in white) and any(files[s] == 2 and ranks[s] <= 4 for s in black):
        return "Открытая Сицилианская"
    if not any(files[s] == 2 for s in black) and not any(files[s] == 3 for s in black) and any(files[s] == 2 and ranks[s] >= 3 for s in white):
        return "Открытая Сицилианская"
    # Scottish / open centre after d4 exd5 exchanges.
    if has(chess.WHITE, 4, 3) and not any(files[s] == 3 for s in black) and not has(chess.BLACK, 4, 6):
        return "Шотландский центр"

    def isolated(color):
        own, other = pawns[color], pawns[not color]
        result = []
        for sq in own:
            file = files[sq]
            if file not in (3, 4):
                continue
            if any(abs(files[s] - file) == 1 for s in own):
                continue
            # No opposing pawn can ever challenge on an adjacent file.
            if not any(abs(files[s] - file) <= 1 for s in other):
                result.append(sq)
        return result

    if isolated(chess.WHITE if side == "white" else chess.BLACK):
        return "Изолированная ферзевая пешка (ваша)"
    if isolated(chess.BLACK if side == "white" else chess.WHITE):
        return "Изолированная ферзевая пешка (соперника)"
    if sorted(files[s] for s in white) == sorted(files[s] for s in black):
        return "Симметричный центр"
    return "Нестандартная / Прочее"
