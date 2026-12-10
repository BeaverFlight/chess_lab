"""Personal decision rates and the first exit from the current opening repertoire."""

from collections import Counter, defaultdict, deque
from statistics import fmean

import chess

from app.db.database import db
from app.services.analytics import selected_games
from app.services.repertoire import position_key, read_chapter

METRICS = {
    "critical": (
        "Единственный ход",
        "Совпадение с первым ходом движка при отрыве от второй линии ≥ 150 cp.",
    ),
    "advantage": (
        "Сохранение перевеса",
        "До хода было ≥ +2 пешек, после осталось ≥ +1,5 пешки.",
    ),
    "recovery": (
        "Ход после ошибки",
        "После своей потери ≥ 100 cp следующий свой ход в той же партии теряет < 100 cp.",
    ),
    "quick": (
        "Быстрые решения с запасом времени",
        "Потеря < 100 cp при затрате до 3 секунд и остатке от минуты. Только ходы с известными часами.",
    ),
    "mate": (
        "Сохранение форсированного мата",
        "До хода движок видел мат за вашу сторону максимум в 5 ходов. После хода мат поставлен или движок по-прежнему видит форсированный мат.",
    ),
}


def book_graph(conn):
    graph = defaultdict(set)
    for side, pgn in conn.execute(
        "SELECT side,pgn FROM studies WHERE kind='repertoire'"
    ):
        game = read_chapter(pgn)
        stack = [(game, game.board())]
        while stack:
            node, board = stack.pop()
            children = graph[side, position_key(board)]
            for child in node.variations:
                if child.nags & {chess.pgn.NAG_BLUNDER, chess.pgn.NAG_MISTAKE}:
                    continue
                children.add(child.move.uci())
                after = board.copy(stack=False)
                after.push(child.move)
                stack.append((child, after))
    return graph


def book_exit(graph, side, moves):
    entered = False
    for index, move in enumerate(moves):
        key = (side, " ".join(move["fen"].split()[:4]))
        options = graph.get(key)
        if options is None:
            continue
        entered = True
        if not options:
            return "end", index
        if move["uci"] not in options:
            return ("own" if move["side"] == side else "opponent"), index
    return ("inside" if entered else "outside"), None


def measurements(side, moves):
    sign = 1 if side == "white" else -1
    previous_error = False
    for move in moves:
        if move["side"] != side:
            continue
        if move["cp_before"] is None or move["cp"] is None:
            previous_error = False
            continue
        if (move["critical_gap_cp"] or 0) >= 150 and move["best"]:
            yield "critical", move, move["uci"] == move["best"]
        if sign * move["cp_before"] >= 200:
            yield "advantage", move, sign * move["cp"] >= 150
        if previous_error:
            yield "recovery", move, move["cpl_loss"] < 100
        if (
            move["spent"] is not None
            and 0 <= move["spent"] <= 3
            and move["clock"] is not None
            and move["clock"] >= 60
        ):
            yield "quick", move, move["cpl_loss"] < 100
        if 0 < (move["mate_before"] or 0) * sign <= 5:
            retained = move["mate"] is not None and (
                move["mate"] * sign > 0 or (move["mate"] == 0 and move["cp"] * sign > 0)
            )
            yield "mate", move, retained
        previous_error = move["cpl_loss"] >= 100


def example(game, move):
    return dict(
        game_id=game["id"],
        ply=move["ply"],
        players=game["white"] + " — " + game["black"],
        san=move["san"],
        played=game["played"][:10],
    )


def aggregate(games, key):
    opportunities = successes = 0
    examples = []
    successful_examples = []
    for facts in reversed(games):
        for name, ex, success in facts:
            if key != name:
                continue
            opportunities += 1
            successes += success
            bucket = successful_examples if success else examples
            if len(bucket) < 3:
                bucket.append(ex)
    return dict(
        n=opportunities,
        successes=successes,
        games=len(games),
        pct=round(100 * successes / opportunities, 1) if opportunities else None,
        examples=examples,
        successful_examples=successful_examples,
    )


def report(username, window=10, **selection):
    if not username and not selection.get("side"):
        return {
            "needs_side": True,
            "sessions": [],
            "openings": [],
            "games": 0,
            "coverage": 0,
            "queue": [],
            "journal_counts": {},
            "history": [],
        }
    with db() as conn:
        conn.execute("BEGIN")
        games = selected_games(conn, username, **selection)
        graph = book_graph(conn)
        cohorts = defaultdict(lambda: deque(maxlen=2 * window))
        journal_counts = Counter()
        openings = {}
        queue = deque(maxlen=12)
        history = []
        coverage = 0
        for game in games:
            side = (
                (
                    "white"
                    if game["white"].casefold() == username.casefold()
                    else "black"
                )
                if username
                else selection["side"]
            )
            sign = 1 if side == "white" else -1
            moves = conn.execute(
                """SELECT m.ply,m.side,m.uci,m.san,m.fen,m.spent,m.clock,r.cp_before,r.cp,r.mate_before,r.mate,
                r.critical_gap_cp,r.cpl_loss,r.best,j.created AS journal_date,
                json_extract(j.feedback,'$.candidate_result') AS rank,
                json_extract(j.feedback,'$.reply_match') AS predicted,
                json_extract(j.feedback,'$.estimate_match') AS evaluated
                FROM moves m LEFT JOIN reviews r USING(game_id,ply)
                LEFT JOIN calculation_journal j USING(game_id,ply) WHERE m.game_id=? ORDER BY m.ply""",
                (game["id"],),
            ).fetchall()
            group = (game["opening"], side)
            entry = openings.setdefault(
                group,
                {
                    "opening": group[0],
                    "side": side,
                    "games": 0,
                    "exits": Counter(),
                    "drift": [],
                    "examples": deque(maxlen=3),
                },
            )
            entry["games"] += 1
            reason, idx = book_exit(graph, side, moves)
            entry["exits"][reason] += 1
            coverage += reason != "outside"
            if idx is not None:
                start = moves[idx]
                later = moves[idx + 5] if idx + 5 < len(moves) else None
                # Exclude mate sentinels from the average in centipawns.
                delta = None
                if later and all(
                    v is not None and abs(v) < 10000
                    for v in (start["cp_before"], later["cp"])
                ):
                    delta = sign * (later["cp"] - start["cp_before"])
                    entry["drift"].append(delta)
                board = chess.Board(start["fen"])
                expected = sorted(
                    board.san(chess.Move.from_uci(uci))
                    for uci in graph.get((side, position_key(board)), ())
                )
                entry["examples"].append(
                    dict(
                        example(game, start),
                        reason=reason,
                        delta_cp=delta,
                        expected=expected,
                    )
                )
            if game["reviewed"]:
                facts = [
                    (name, example(game, m), correct)
                    for name, m, correct in measurements(side, moves)
                ]
                cohorts[game["category"]].append(facts)
            candidate = None
            priority = (-1, -1)
            for m in moves:
                if m["side"] != side:
                    continue
                if m["journal_date"]:
                    journal_counts["total"] += 1
                    journal_counts["considered"] += m["rank"] in ("first", "second")
                    journal_counts["replies"] += m["predicted"] is not None
                    journal_counts["correct_replies"] += bool(m["predicted"])
                    journal_counts["correct_estimates"] += bool(m["evaluated"])
                    history.append({**example(game, m), "created": m["journal_date"]})
                elif (
                    game["reviewed"]
                    and m["best"]
                    and m["cp_before"] is not None
                    and (
                        (m["critical_gap_cp"] or 0) >= 150
                        or (m["cpl_loss"] or 0) >= 100
                    )
                ):
                    rank = (m["cpl_loss"] or 0, m["critical_gap_cp"] or 0)
                    if rank > priority:
                        candidate, priority = m, rank
            if candidate is not None:
                queue.append(example(game, candidate))
    sessions = []
    for category, recent in sorted(cohorts.items()):
        cohort = list(recent)
        metrics = []
        for key, (title, definition) in METRICS.items():
            current = aggregate(cohort[-window:], key)
            past = aggregate(cohort[-2 * window : -window], key)
            delta = (
                None
                if None in (current["pct"], past["pct"])
                else round(current["pct"] - past["pct"], 1)
            )
            metrics.append(
                dict(
                    key=key,
                    title=title,
                    definition=definition,
                    current=current,
                    previous=past,
                    delta=delta,
                )
            )
        sessions.append(dict(category=category, metrics=metrics))
    for entry in openings.values():
        changes = entry.pop("drift")
        entry.update(
            delta_cp=round(fmean(changes)) if changes else None,
            n=len(changes),
            examples=list(reversed(entry["examples"])),
        )
    return dict(
        needs_side=False,
        games=len(games),
        coverage=coverage,
        journal_counts=journal_counts,
        sessions=sessions,
        openings=sorted(openings.values(), key=lambda x: (-x["games"], x["opening"])),
        queue=list(reversed(queue)),
        history=sorted(history, key=lambda x: x["created"], reverse=True)[:12],
    )
