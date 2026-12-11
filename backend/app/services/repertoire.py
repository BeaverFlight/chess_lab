import io
from collections import defaultdict

import chess
import chess.pgn

from app.db.database import db, required, rows
from app.services.pgn_importer import parse_games


def read_chapter(pgn):
    games = list(parse_games(pgn))
    if len(games) != 1:
        raise ValueError("Для одной главы нужен PGN одной партии или позиции")
    return games[0]


def tree(node, transpositions=None):
    result = {
        "bad": chess.pgn.NAG_MISTAKE in node.nags,
        "uci": node.move.uci() if node.move else "",
        "san": node.san() if node.move else "",
        "comment": node.comment,
        "children": [tree(child, transpositions) for child in node.variations],
    }
    if transpositions:
        count=transpositions.get(position_key(node.board()),0)
        if count>1: result["transpositions"]=count
    return result


def edited_pgn(request):
    game = read_chapter(request.pgn)
    if getattr(request, "tree", None) is not None:
        stack = [(game, game.board(), request.tree)]
        while stack:
            node, board, edit = stack.pop()
            node.comment = edit.comment
            existing = {v.move: v for v in node.variations}
            for branch in edit.children:
                move = board.parse_uci(branch.uci)
                child = existing.get(move) or node.add_variation(move)
                following = board.copy(stack=False)
                following.push(move)
                stack.append((child, following, branch))
    return str(game)


def save_chapter(request, chapter_id=None):
    values = (request.title, request.kind, request.side, request.book, edited_pgn(request))
    with db() as conn:
        if chapter_id:
            cursor = conn.execute(
                """UPDATE studies SET title=?,kind=?,side=?,book=?,pgn=?,updated=CURRENT_TIMESTAMP
                WHERE id=?""",
                (*values, chapter_id),
            )
            if not cursor.rowcount:
                raise KeyError("Глава не найдена")
        else:
            chapter_id = conn.execute(
                "INSERT INTO studies(title,kind,side,book,pgn) VALUES(?,?,?,?,?)", values
            ).lastrowid
        from app.services.opening_intelligence import sync_studies_to_graph
        sync_studies_to_graph(conn)
    return chapter(chapter_id)


def chapter(chapter_id):
    row = required("SELECT * FROM studies WHERE id=?", (chapter_id,))
    game = read_chapter(row["pgn"])
    transpositions={}
    if row["kind"]=="repertoire":
        transpositions={r["pos_key"]:r["n"] for r in rows("""SELECT n.pos_key,count(*) AS n
            FROM opening_graph_nodes n JOIN opening_graph_edges e ON e.to_node_id=n.id
            WHERE n.side=? AND n.active=1 AND e.active=1 GROUP BY n.id HAVING count(*)>1""",(row["side"],))}
    return {**row, "fen": game.board().fen(), "tree": tree(game, transpositions)}


def position_key(board):
    return " ".join(board.fen().split()[:4])


def deviations(username, game_id=None):
    if not username:
        raise ValueError("Укажите своё шахматное имя в настройках")
    book = defaultdict(set)
    for line in rows("SELECT side,pgn FROM studies WHERE kind='repertoire'"):
        game = chess.pgn.read_game(io.StringIO(line["pgn"]))
        stack = [(game, game.board())]
        while stack:
            node, board = stack.pop()
            for child in node.variations:
                if chess.pgn.NAG_MISTAKE in child.nags:
                    continue
                if board.turn == (line["side"] == "white"):
                    book[line["side"], position_key(board)].add(child.move.uci())
                following = board.copy(stack=False)
                following.push(child.move)
                stack.append((child, following))
    result = []
    seen = set()
    query = """SELECT m.*,g.white,g.black FROM moves m JOIN games g ON g.id=m.game_id
               WHERE ((m.side='white' AND g.white=? COLLATE NOCASE) OR
               (m.side='black' AND g.black=? COLLATE NOCASE)) AND (? IS NULL OR g.id=?) ORDER BY g.played DESC,m.ply"""
    for move in rows(query, (username, username, game_id, game_id)):
        game_id = move["game_id"]
        if game_id in seen:
            continue
        board = chess.Board(move["fen"])
        expected = book.get((move["side"], position_key(board)))
        if expected and move["uci"] not in expected:
            seen.add(game_id)
            result.append(
                {
                    "game_id": game_id,
                    "ply": move["ply"],
                    "san": move["san"],
                    "players": f"{move['white']} — {move['black']}",
                    "expected": sorted(board.san(chess.Move.from_uci(m)) for m in expected),
                }
            )
    return result


def import_book(request):
    count = 0
    with db() as conn:
        for count, game in enumerate(parse_games(request.pgn), 1):
            title = game.headers.get("ChapterName") or game.headers.get("Event")
            if title in (None, "?"):
                title = f"Глава {count}"
            conn.execute(
                "INSERT INTO studies(title,kind,side,book,pgn) VALUES(?,?,?,?,?)",
                (title, request.kind, request.side, request.title, str(game)),
            )
        from app.services.opening_intelligence import sync_studies_to_graph
        sync_studies_to_graph(conn)
    if not count:
        raise ValueError("В книге нет глав")
    return {"chapters": count}


def position_stats(fen, username, side):
    from app.schemas.models import valid_fen

    key = position_key(chess.Board(valid_fen(fen)))
    player = "white" if side == "white" else "black"
    # A draw by repetition can visit the same position multiple times in one game.
    query = f"""SELECT g.id,g.result,m.side,r.strict_accuracy,r.cp_before FROM moves m JOIN games g ON m.game_id=g.id
              LEFT JOIN reviews r USING(game_id,ply) WHERE m.fen GLOB ? AND g.{player}=? COLLATE NOCASE"""
    games = {}
    accuracy = []
    for r in rows(query, (key + " *", username)):
        games[r["id"]] = r["result"]
        if r["side"] == side and r["cp_before"] is not None:
            accuracy.append(r["strict_accuracy"])
    for final in rows(
        f"SELECT id,result FROM games WHERE end_key=? AND {player}=? COLLATE NOCASE", (key, username)
    ):
        games[final["id"]] = final["result"]
    completed = [result for result in games.values() if result != "*"]

    def percentage(result):
        return round(100 * completed.count(result) / len(completed), 1) if completed else None

    win, loss = ("1-0", "0-1") if side == "white" else ("0-1", "1-0")
    return {
        "games": len(games),
        "win_pct": percentage(win),
        "draw_pct": percentage("1/2-1/2"),
        "loss_pct": percentage(loss),
        "strict_accuracy": round(sum(accuracy) / len(accuracy), 1) if accuracy else None,
    }
