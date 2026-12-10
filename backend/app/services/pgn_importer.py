import hashlib
import io
import re

import chess
import chess.pgn

from app.db.database import db

SIDE = {True: "white", False: "black"}


def parse_games(text):
    stream = io.StringIO(text.lstrip("\ufeff"))
    while game := chess.pgn.read_game(stream):
        if game.errors:
            raise ValueError("Ошибка в записи PGN: " + str(game.errors[0]))
        if (
            game.headers.is_chess960()
            or type(game.board()) is not chess.Board
            or not game.board().is_valid()
        ):
            raise ValueError("Поддерживаются только корректные позиции классических шахмат")
        yield game


def phase(board):
    weight = sum(
        len(board.pieces(p, c)) * w
        for c in chess.COLORS
        for p, w in [(chess.QUEEN, 4), (chess.ROOK, 2), (chess.BISHOP, 1), (chess.KNIGHT, 1)]
    )
    if weight <= 8:
        return "Эндшпиль"
    return "Дебют" if board.fullmove_number <= 12 else "Миттельшпиль"


def time_control(value):
    match = re.fullmatch(r"(\d+)(?:\+(\d+))?", value)
    if not match:
        return None, None, "Другое"
    base, inc = int(match[1]), int(match[2] or 0)
    estimate = base + 40 * inc
    group = (
        "Пуля"
        if estimate < 180
        else "Блиц"
        if estimate < 600
        else "Рапид"
        if estimate < 3600
        else "Классика"
    )
    return base, inc, group


def store_game(conn, game, metadata, *, return_id=False):
    h, board = game.headers, game.board()
    start = board.fen()
    control = h.get("TimeControl", "?")
    base, inc, category = time_control(control)
    clocks = {chess.WHITE: base, chess.BLACK: base}
    moves = []
    for ply, node in enumerate(game.mainline(), 1):
        move, turn = node.move, board.turn
        clock = node.clock()
        spent = None if None in (clock, clocks[turn], inc) else max(0, clocks[turn] + inc - clock)
        moves.append(
            (
                ply,
                SIDE[turn],
                board.san(move),
                move.uci(),
                board.fen(),
                chess.piece_symbol(board.piece_type_at(move.from_square)),
                phase(board),
                clock,
                spent,
            )
        )
        clocks[turn] = clock
        board.push(move)
    if not moves:
        raise ValueError("В партии нет ходов")
    played = h.get("UTCDate", h.get("Date", "?")).replace(".", "-")
    if clock_time := h.get("UTCTime"):
        played += " " + clock_time
    identity = [
        h["White"].casefold(),
        h["Black"].casefold(),
        played,
        control,
        start,
        *[m[3] for m in moves],
    ]
    fingerprint = hashlib.sha256("|".join(identity).encode()).hexdigest()
    url = metadata.get("url") or h.get("Link")
    if not url and re.search(r"chess\.com/game/", h.get("Site", "")):
        url = h["Site"]
    opening = h.get("Opening") or h.get("ECOUrl", "").split("/")[-1].replace("-", " ") or "Без названия"
    cur = conn.execute(
        """INSERT OR IGNORE INTO games(fingerprint,url,white,black,result,played,opening,eco,
        control,category,start_fen,pgn) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            fingerprint,
            url,
            h["White"],
            h["Black"],
            h["Result"],
            played,
            opening,
            h.get("ECO", ""),
            control,
            category,
            start,
            str(game),
        ),
    )
    ratings = [
        metadata.get(color, {}).get("rating") or h.get(header)
        for color, header in (("white", "WhiteElo"), ("black", "BlackElo"))
    ]
    ratings = [int(v) if str(v).isdigit() else None for v in ratings]
    conn.execute(
        """UPDATE games SET white_elo=coalesce(?,white_elo),black_elo=coalesce(?,black_elo),
        termination=coalesce(?,termination),is_rated=coalesce(?,is_rated),ply_count=?,end_key=?
        WHERE fingerprint=? OR url=?""",
        (
            *ratings,
            h.get("Termination"),
            metadata.get("rated"),
            len(moves),
            " ".join(board.fen().split()[:4]),
            fingerprint,
            url,
        ),
    )
    if cur.rowcount:
        conn.executemany(
            "INSERT INTO moves(game_id,ply,side,san,uci,fen,piece,phase,clock,spent) VALUES(?,?,?,?,?,?,?,?,?,?)",
            [(cur.lastrowid, *m) for m in moves],
        )
    if return_id:
        return conn.execute("SELECT id FROM games WHERE fingerprint=? OR url=?", (fingerprint,url)).fetchone()[0]
    return cur.rowcount


def import_pgn(text, metadata=None):
    added = total = 0
    with db() as conn:
        for game in parse_games(text):
            added += store_game(conn, game, metadata or {})
            total += 1
    if total == 0:
        raise ValueError("PGN не содержит партий")
    return {"added": added, "duplicates": total - added}
