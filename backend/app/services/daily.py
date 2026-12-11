import json
from collections import defaultdict
from datetime import date, timedelta

import chess.pgn

from app.config import settings
from app.db.database import db, drill_db, required
from app.services import analytics
from app.services.repertoire import position_key, read_chapter
from app.services.training import now, record_progress

MOTIFS = {
    "вилка": "fork",
    "связка": "pin",
    "тихий ход": "quietMove",
    "вскрытое": "discoveredAttack",
    "висящая": "hangingPiece",
    "последней горизонтали": "backRankMate",
    "упущенный мат": "mateIn2",
    "размен": "capturingDefender",
    "промежуточ": "intermezzo",
    "мат": "defensiveMove",
    "защит": "defensiveMove",
}


def repertoire(conn):
    chapters = conn.execute(
        "SELECT side,pgn FROM studies WHERE kind='repertoire'"
    ).fetchall()
    starter = not chapters
    if not starter:
        from app.services.opening_intelligence import sync_studies_to_graph
        sync_studies_to_graph(conn)
        ids=[r[0] for r in conn.execute("""SELECT c.id FROM repertoire_cards c
            JOIN opening_graph_nodes n ON n.side=c.side AND n.pos_key=c.position_key
            WHERE n.active=1 AND EXISTS(SELECT 1 FROM opening_graph_edges e
            WHERE e.from_node_id=n.id AND e.active=1 AND e.quality<>'bad')""")]
        return ids, False
    if starter:
        chapters = conn.execute(
            "SELECT side,pgn FROM content.master_games WHERE collection LIKE '%репертуара%'"
        ).fetchall()
    answers = defaultdict(set)
    positions = {}
    for side, pgn in chapters:
        game = read_chapter(pgn)
        stack = [(game, game.board(), 0)]
        while stack:
            node, board, ply = stack.pop()
            for child in node.variations:
                if child.nags & {chess.pgn.NAG_MISTAKE, chess.pgn.NAG_BLUNDER}:
                    continue
                if board.turn == (side == "white"):
                    key = (side, position_key(board))
                    answers[key].add(child.move.uci())
                    positions[key] = board.fen()
                if not starter or ply < 11:
                    following = board.copy(stack=False)
                    following.push(child.move)
                    stack.append((child, following, ply + 1))
    ids = []
    for key, moves in answers.items():
        ids.append(
            conn.execute(
                """INSERT INTO repertoire_cards(side,position_key,fen,moves) VALUES(?,?,?,?)
            ON CONFLICT(side,position_key) DO UPDATE SET moves=excluded.moves RETURNING id""",
                (*key, positions[key], json.dumps(sorted(moves))),
            ).fetchone()[0]
        )
    return ids, starter


def theme_preferences():
    username = settings().username
    causes = analytics.report(username)["causes"] if username else []
    causes.sort(key=lambda c: -c["count"] * (c["avg_win_loss"] or 0))
    result = []
    for cause in causes:
        for name, theme in MOTIFS.items():
            if name in cause["theme"].lower() and theme not in result:
                result.append(theme)
                break
    return list(dict.fromkeys([*result, "defensiveMove", "fork"]))[:2]


def build(conn):
    items = []

    def add(kind, ids, **extra):
        items.extend(dict(kind=kind, id=i, done=False, **extra) for i in ids)

    def select(kind, table, count, extra=""):
        return [
            r[0]
            for r in conn.execute(
                f"""SELECT t.id FROM {table} t LEFT JOIN library_progress p
            ON p.item_type=? AND p.item_id=t.id WHERE 1=1 {extra}
            ORDER BY coalesce(p.attempts,0),random() LIMIT ?""",
                (kind, count),
            )
        ]

    add("blunder", select("blunder", "blunder_drills", 2))
    themes = theme_preferences()
    seen = set()
    for theme, n in zip(themes, (3, 2)):
        rows = conn.execute(
            """SELECT t.puzzle_id FROM content.lib_puzzle_themes t LEFT JOIN library_progress p
            ON p.item_type='puzzle' AND p.item_id=t.puzzle_id WHERE t.theme=?
            ORDER BY coalesce(p.attempts,0),random() LIMIT 8""",
            (theme,),
        )
        ids = [r[0] for r in rows if r[0] not in seen][:n]
        seen.update(ids)
        add("puzzle", ids, theme=theme)
    add("exchange", select("exchange", "exchange_drills", 1))
    add("prophylaxis", select("prophylaxis", "prophylaxis_drills", 1))
    add(
        "endgame",
        select("endgame", "endgame_lessons", 1, "AND coalesce(p.wins,0)<t.target_wins"),
    )
    ids, starter = repertoire(conn)
    if ids:
        due = conn.execute(
            """SELECT c.id FROM repertoire_cards c LEFT JOIN library_progress p
            ON p.item_type='repertoire' AND p.item_id=c.id WHERE c.id IN (SELECT value FROM json_each(?))
            AND (p.due IS NULL OR p.due<=?) ORDER BY coalesce(p.due,''),random() LIMIT 5""",
            (json.dumps(ids), now()),
        )
        add("repertoire", [r[0] for r in due], starter=starter)
    return items


def playlist():
    today = date.today()
    with drill_db() as conn:
        row = conn.execute(
            "SELECT * FROM daily_sessions WHERE session_date=?", (today.isoformat(),)
        ).fetchone()
        if not row:
            items = build(conn)
            conn.execute(
                "INSERT OR IGNORE INTO daily_sessions(session_date,playlist_json,total) VALUES(?,?,?)",
                (today.isoformat(), json.dumps(items), len(items)),
            )
            row = conn.execute(
                "SELECT * FROM daily_sessions WHERE session_date=?",
                (today.isoformat(),),
            ).fetchone()
        days = {
            r[0]
            for r in conn.execute(
                "SELECT session_date FROM daily_sessions WHERE completed=total AND total>0"
            )
        }
        day = today if today.isoformat() in days else today - timedelta(days=1)
        streak = 0
        while day.isoformat() in days:
            streak += 1
            day -= timedelta(days=1)
        return dict(
            date=row["session_date"],
            items=json.loads(row["playlist_json"]),
            completed=row["completed"],
            total=row["total"],
            streak=streak,
        )


def credit(conn, kind, key):
    row = conn.execute(
        "SELECT * FROM daily_sessions WHERE session_date=?", (date.today().isoformat(),)
    ).fetchone()
    if not row:
        return
    items = json.loads(row["playlist_json"])
    for item in items:
        if item["kind"] == kind and item["id"] == key and not item["done"]:
            item["done"] = True
            conn.execute(
                """UPDATE daily_sessions SET completed=completed+1,playlist_json=?,updated=CURRENT_TIMESTAMP
                WHERE id=?""",
                (json.dumps(items), row["id"]),
            )
            break


def repertoire_attempt(key, token):
    row = required("SELECT * FROM repertoire_cards WHERE id=?", (key,))
    board = chess.Board(row["fen"])
    move = board.parse_uci(token)
    moves = json.loads(row["moves"])
    correct = move.uci() in moves
    record_progress("repertoire", key, correct)
    return {
        "correct": correct,
        "moves": [board.san(chess.Move.from_uci(m)) for m in moves],
    }


def skills():
    with drill_db() as conn:

        def count(sql):
            return conn.execute(sql).fetchone()[0]

        progress = {
            (r["item_type"], r["item_id"]): r["wins"]
            for r in conn.execute("SELECT * FROM library_progress")
        }
        ends = list(conn.execute("SELECT id,target_wins FROM endgame_lessons"))
        masters = [
            r[0]
            for r in conn.execute(
                "SELECT id FROM content.master_games UNION ALL SELECT -id FROM master_lessons"
            )
        ]
        themes = list(
            conn.execute("""SELECT t.theme,max(coalesce(p.wins,0)) FROM content.lib_puzzle_themes t
            LEFT JOIN library_progress p ON p.item_id=t.puzzle_id AND p.item_type='puzzle' GROUP BY t.theme""")
        )
        ids, starter = repertoire(conn)
        user = settings().username
        last = analytics.report(user, last_n=10) if user else None
        ready = last and last["games"] == last["reviewed"] == 10
        met = (
            (
                int((last["combat_accuracy"] or 0) >= 80)
                + int(not any(c["theme"] == "Упущенный мат" for c in last["causes"]))
            )
            if ready
            else 0
        )
        return dict(
            games=count("SELECT count(*) FROM games"),
            reviewed=count("SELECT count(*) FROM games WHERE reviewed=1"),
            branches=[
                (
                    "Академия эндшпилей",
                    sum(progress.get(("endgame", i), 0) >= n for i, n in ends),
                    len(ends),
                ),
                ("Тактические мотивы", sum(n > 0 for _, n in themes), len(themes)),
                (
                    "Партии мастеров",
                    sum(("master", i) in progress for i in masters),
                    len(masters),
                ),
                (
                    "Репертуар" + (" · образцовые партии" if starter else ""),
                    sum(progress.get(("repertoire", i), 0) > 0 for i in ids),
                    len(ids),
                ),
                (
                    "Последние 10 партий · боевая точность ≥ 80% и без упущенных матов",
                    met,
                    2,
                ),
            ],
        )
