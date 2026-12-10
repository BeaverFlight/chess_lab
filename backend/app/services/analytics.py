import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime

from app.db.database import db, rows

PIECES = {"p": "Пешка", "n": "Конь", "b": "Слон", "r": "Ладья", "q": "Ферзь", "k": "Король"}


@dataclass
class Average:
    total: float = 0.0
    count: int = 0

    def add(self, value):
        self.total += value
        self.count += 1

    def result(self):
        return round(self.total / self.count, 1) if self.count else None


def report(username, category=""):
    games = rows(
        """SELECT id,white,black,played,result,category,opening,eco,reviewed FROM games
        WHERE (?='' OR white=? COLLATE NOCASE OR black=? COLLATE NOCASE)
        AND (?='' OR category=?) ORDER BY played,id""",
        (username, username, username, category, category),
    )
    counts = Counter()
    openings = defaultdict(Counter)
    sessions = []
    previous = None
    for game in games:
        side = "white" if game["white"].casefold() == username.casefold() else "black"
        won = (game["result"], side) in {("1-0", "white"), ("0-1", "black")}
        outcome = (
            "Ничья"
            if game["result"] == "1/2-1/2"
            else "Без результата"
            if game["result"] == "*"
            else ("Победа" if won else "Поражение")
            if username
            else ("Победа белых" if game["result"] == "1-0" else "Победа чёрных")
        )
        counts[outcome] += 1
        openings[game["opening"]][outcome] += 1
        if " " not in game["played"]:
            continue
        try:
            moment = datetime.fromisoformat(game["played"])
        except ValueError:
            continue
        if previous is None or (moment - previous).total_seconds() > 3600:
            sessions.append({"start": game["played"], "games": 0, "wins": 0})
        sessions[-1]["games"] += 1
        sessions[-1]["wins"] += int(outcome == "Победа")
        previous = moment
    groups = {k: defaultdict(Average) for k in ("phase", "piece", "time", "days")}
    accuracy = Average()
    mistakes = Counter()
    motifs = Counter()
    query = """SELECT m.piece,m.phase,m.clock,r.accuracy,r.label,r.motifs,g.played FROM reviews r
               JOIN moves m USING(game_id,ply) JOIN games g ON g.id=m.game_id
               WHERE (?='' OR (m.side='white' AND g.white=? COLLATE NOCASE) OR
               (m.side='black' AND g.black=? COLLATE NOCASE)) AND (?='' OR category=?)"""
    with db() as conn:
        for move in conn.execute(query, (username, username, username, category, category)):
            value = move["accuracy"]
            accuracy.add(value)
            mistakes[move["label"]] += 1
            motifs.update(json.loads(move["motifs"]))
            groups["phase"][move["phase"]].add(value)
            groups["piece"][PIECES[move["piece"]]].add(value)
            groups["days"][move["played"][:10]].add(value)
            clock = move["clock"]
            if clock is not None:
                bucket = (
                    "< 10 сек"
                    if clock < 10
                    else "10–59 сек"
                    if clock < 60
                    else "1–5 мин"
                    if clock < 300
                    else "5+ мин"
                )
                groups["time"][bucket].add(value)
    critical = rows(
        """SELECT r.game_id,r.ply,m.san,r.label,r.loss,g.white,g.black
                     FROM reviews r JOIN moves m USING(game_id,ply) JOIN games g ON g.id=m.game_id
                     WHERE r.loss>=10 AND (?='' OR (m.side='white' AND g.white=? COLLATE NOCASE)
                     OR (m.side='black' AND g.black=? COLLATE NOCASE)) AND (?='' OR g.category=?)
                     ORDER BY r.loss DESC, g.played DESC, r.ply LIMIT 10""",
        (username, username, username, category, category),
    )
    return {
        "personal": bool(username),
        "critical": critical,
        "games": len(games),
        "reviewed": sum(g["reviewed"] for g in games),
        "moves": accuracy.count,
        "accuracy": accuracy.result(),
        "results": counts,
        "labels": mistakes,
        "motifs": motifs,
        "sessions": sessions[::-1][:30],
        "openings": [
            {"name": k, "games": sum(v.values()), "results": v}
            for k, v in sorted(openings.items(), key=lambda x: -sum(x[1].values()))[:15]
        ],
        **{
            group: [
                {"name": name, "value": v.result(), "n": v.count}
                for name, v in (sorted(data.items()) if group == "days" else data.items())
            ]
            for group, data in groups.items()
        },
    }
