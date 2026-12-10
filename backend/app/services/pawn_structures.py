"""Deterministic pawn-structure and king-safety classification."""

import chess


OTHER = "Нестандартная / Прочее"


def _files(board, color):
    return {
        chess.square_file(square)
        for square in board.pieces(chess.PAWN, color)
    }


def _at(board, color, square_name):
    return chess.parse_square(square_name) in board.pieces(chess.PAWN, color)


def classify_pawn_structure(board: chess.Board, side: str = "white") -> str:
    white, black = chess.WHITE, chess.BLACK
    wf, bf = _files(board, white), _files(board, black)
    own = white if side == "white" else black
    own_files = wf if own == white else bf

    if (
        _at(board, white, "d5")
        and _at(board, white, "e4")
        and _at(board, black, "d6")
        and _at(board, black, "e5")
    ):
        return "Староиндийский закрытый центр"
    if (
        _at(board, white, "d4")
        and _at(board, white, "e5")
        and _at(board, black, "d5")
        and _at(board, black, "e6")
    ):
        return "Французская цепь"
    if (
        _at(board, white, "c3")
        and _at(board, white, "d4")
        and _at(board, black, "c6")
        and _at(board, black, "d5")
        and _at(board, black, "e6")
        and 4 not in wf
    ):
        return "Карлсбадская структура"
    if 4 in wf and 3 not in wf and {3, 4} <= bf and 2 not in bf:
        return "Открытая сицилианка"
    if _at(board, white, "e4") and 3 not in wf and 4 not in bf:
        return "Шотландский центр"
    if 3 in own_files and not {2, 4}.intersection(own_files):
        return "Изолированная ферзевая пешка (своя)"
    opponent_files = bf if own == white else wf
    if 3 in opponent_files and not {2, 4}.intersection(opponent_files):
        return "Изолированная ферзевая пешка (чужая)"
    if (
        (_at(board, white, "d4") and _at(board, black, "d5"))
        or (_at(board, white, "e4") and _at(board, black, "e5"))
    ) and wf == bf:
        return "Симметричный центр"
    return OTHER
