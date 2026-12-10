import json
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from statistics import fmean

from app.db.database import db
from app.engine.evaluator import win_percent
from app.engine.scores import Mean, Scores

PIECES = {"p": "Пешка", "n": "Конь", "b": "Слон", "r": "Ладья", "q": "Ферзь", "k": "Король"}


def selected_games(
    conn, username, category="", side="", rated_only=True, min_moves=8, last_n=None, days=0
):
    conditions, args = ["ply_count>=?"], [min_moves * 2 - 1]
    if username:
        colors = [side] if side in ("white", "black") else ["white", "black"]
        conditions.append("(" + " OR ".join(f"{c}=? COLLATE NOCASE" for c in colors) + ")")
        args.extend([username] * len(colors))
    if category:
        conditions.append("category=?")
        args.append(category)
    if rated_only:
        conditions.append("is_rated=1")
    if days:
        conditions.append("played>=? AND substr(played,1,4) GLOB '[0-9][0-9][0-9][0-9]'")
        args.append((datetime.now(timezone.utc) - timedelta(days=days)).date().isoformat())
    sql = (
        "SELECT * FROM games WHERE "
        + " AND ".join(conditions)
        + " ORDER BY played DESC,id DESC LIMIT ?"
    )
    return [dict(r) for r in conn.execute(sql, (*args, last_n or -1))][::-1]


class Segment:
    def __init__(self):
        self.strict = Mean()
        self.blunders = Mean()

    def add(self, move):
        self.strict.add(move["strict_accuracy"])
        self.blunders.add(100 * int(move["label"] == "Зевок"))

    def result(self, name):
        return dict(
            name=name, n=self.strict.n, value=self.strict.value(1), blunder_rate=self.blunders.value(1)
        )


class Evidence:
    """Count every occurrence; retain the five largest losses from distinct games."""

    def __init__(self):
        self.loss = Mean()
        self.win_loss = Mean()
        self.best = {}

    def add(self, m):
        self.loss.add(m["cpl_loss"])
        self.win_loss.add(m["loss"])
        gid = m["game_id"]
        existing = self.best.get(gid)
        if existing and existing["cpl_loss"] >= m["cpl_loss"]:
            return
        self.best[gid] = {k: m[k] for k in ("game_id", "ply", "san", "uci", "best", "cpl_loss", "fen")}
        try:
            import chess

            position = chess.Board(m["fen"])
            self.best[gid]["best_san"] = (
                position.san(chess.Move.from_uci(m["best"])) if m["best"] else "—"
            )
        except (ValueError, TypeError):
            self.best[gid]["best_san"] = "—"
        if len(self.best) > 5:
            del self.best[min(self.best, key=lambda g: self.best[g]["cpl_loss"])]

    def result(self):
        return dict(
            count=self.loss.n,
            average_loss=self.loss.value(1),
            avg_win_loss=self.win_loss.value(1),
            examples=sorted(self.best.values(), key=lambda m: -m["cpl_loss"]),
        )


def report(username, category="", side="", rated_only=True, min_moves=8, last_n=None, days=0):
    own, opponent = Scores(), Mean()
    critical, sessions, blown = [], [], []
    groups = {
        k: defaultdict(Segment) for k in ("phase", "piece", "time", "days", "spent", "session_position")
    }
    labels, motifs, results, matrix = Counter(), Counter(), Counter(), Counter()
    reasons, openings = defaultdict(Evidence), defaultdict(Counter)
    bad = Evidence()
    streak, previous = 0, None
    streaks = {"После 3+ побед": [], "После 2+ поражений": []}
    with db() as conn:
        games = selected_games(conn, username, category, side, rated_only, min_moves, last_n, days)
        for game in games:
            player = (
                ("white" if game["white"].casefold() == username.casefold() else "black")
                if username
                else side
            )
            result = game["result"]
            won = (result, player) in {("1-0", "white"), ("0-1", "black")}
            drawn = result == "1/2-1/2"
            outcome = (
                "Без результата"
                if result == "*"
                else "Ничья"
                if drawn
                else (
                    ("Победа" if won else "Поражение")
                    if player
                    else ("Победа белых" if result == "1-0" else "Победа чёрных")
                )
            )
            results[outcome] += 1
            openings[game["opening"]][outcome] += 1
            if player and result != "*":
                if streak >= 3:
                    streaks["После 3+ побед"].append(won)
                if streak <= -2:
                    streaks["После 2+ поражений"].append(won)
                streak = max(0, streak) + 1 if won else 0 if drawn else min(0, streak) - 1
            try:
                moment = datetime.fromisoformat(game["played"]) if " " in game["played"] else None
            except ValueError:
                moment = None
            slot = None
            if moment:
                if previous is None or (moment - previous).total_seconds() > 1800:
                    sessions.append(dict(start=game["played"], games=0, wins=0))
                sessions[-1]["games"] += 1
                sessions[-1]["wins"] += int(won)
                slot = min(4, sessions[-1]["games"])
                previous = moment
            records = conn.execute(
                """SELECT r.game_id,r.ply,r.cp,r.cp_before,r.best,r.strict_accuracy,r.is_competitive,r.is_top1,r.cpl_loss,
                r.accuracy,r.label,r.loss,r.motifs,r.allowed_motifs,r.missed_motifs,r.is_bad_exchange,
                m.side,m.phase,m.piece,m.fen,m.san,m.uci,m.spent,m.clock,m.psych_tags
                FROM reviews r JOIN moves m USING(game_id,ply) WHERE game_id=? AND cp_before IS NOT NULL ORDER BY ply""",
                (game["id"],),
            )
            previous_chance = 0
            peak = 0
            drop = None
            last_ply = 0
            for row in records:
                m = dict(row)
                last_ply = m["ply"]
                if player:
                    sign = 1 if player == "white" else -1
                    pre, post = (win_percent(sign * m[k]) for k in ("cp_before", "cp"))
                    peak = max(peak, pre, post)
                    if post >= 80:
                        drop = None
                    elif max(pre, previous_chance) >= 80:
                        drop = m["ply"]
                    previous_chance = post
                if player and player != m["side"]:
                    opponent.add(m["strict_accuracy"])
                    continue
                own.add(m)
                labels[m["label"]] += 1
                motifs.update(json.loads(m["motifs"]))
                for group, key in (
                    ("phase", m["phase"]),
                    ("piece", PIECES[m["piece"]]),
                    ("days", game["played"][:10]),
                ):
                    groups[group][key].add(m)
                if m["clock"] is not None:
                    t = m["clock"]
                    groups["time"][
                        "< 10 сек"
                        if t < 10
                        else "10–59 сек"
                        if t < 60
                        else "1–5 мин"
                        if t < 300
                        else "5+ мин"
                    ].add(m)
                if m["spent"] is not None:
                    t = m["spent"]
                    groups["spent"][
                        "≤ 3 с"
                        if t <= 3
                        else "4–15 с"
                        if t <= 15
                        else "16–30 с"
                        if t <= 30
                        else "> 30 с"
                    ].add(m)
                if slot:
                    groups["session_position"][str(slot) + ("+" if slot == 4 else "-я")].add(m)
                for field in ("allowed_motifs", "missed_motifs"):
                    for tag in json.loads(m[field]):
                        reasons[field, tag].add(m)
                        for psych in json.loads(m["psych_tags"]):
                            matrix[tag, psych] += 1
                if m["is_bad_exchange"]:
                    bad.add(m)
                if m["loss"] >= 5 or m["cpl_loss"] >= 100:
                    critical.append(
                        {
                            **{
                                k: m[k]
                                for k in (
                                    "game_id",
                                    "ply",
                                    "san",
                                    "label",
                                    "loss",
                                    "cpl_loss",
                                    "fen",
                                    "best",
                                )
                            },
                            "white": game["white"],
                            "black": game["black"],
                        }
                    )
                    if len(critical) > 10:
                        critical.remove(min(critical, key=lambda item: item["cpl_loss"]))
            if player and not won and result != "*" and peak >= 80:
                blown.append(
                    dict(
                        game_id=game["id"],
                        side=player,
                        players=game["white"] + " — " + game["black"],
                        peak_win_pct=round(peak, 1),
                        ply=drop or last_ply,
                        ended_with_advantage=drop is None,
                    )
                )
    scores = own.result()
    opp = opponent.value()
    return {
        **scores,
        "opp_accuracy": opp,
        "accuracy_edge": round(scores["strict_accuracy"] - opp, 2)
        if own.strict.n and opp is not None
        else None,
        "games": len(games),
        "reviewed": sum(g["reviewed"] for g in games),
        "moves": own.strict.n,
        "accuracy": scores["practical_accuracy"],
        "personal": bool(username),
        "results": results,
        "labels": labels,
        "motifs": motifs,
        "sessions": sessions[::-1][:30],
        "blown_wins": blown[::-1],
        "critical": sorted(critical, key=lambda m: -m["cpl_loss"])[:10],
        "bad_exchanges": bad.result(),
        "causes": [
            dict(kind=kind, theme=tag, **ms.result())
            for (kind, tag), ms in sorted(reasons.items(), key=lambda item: -item[1].loss.n)
        ],
        "psych_matrix": [dict(motif=m, tag=t, count=n) for (m, t), n in matrix.most_common()],
        "streaks": [
            dict(name=k, n=len(v), win_rate=round(100 * fmean(v), 1) if v else None)
            for k, v in streaks.items()
        ],
        "openings": [
            dict(name=k, games=sum(v.values()), results=v)
            for k, v in sorted(openings.items(), key=lambda item: -sum(item[1].values()))[:15]
        ],
        **{k: [segment.result(name) for name, segment in v.items()] for k, v in groups.items()},
    }
