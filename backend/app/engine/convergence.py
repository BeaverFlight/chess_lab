"""Metrics computed only from complete MultiPV iterations."""
import statistics


def summarize(points):
    tail = points[-4:]
    scores = [p["score_cp"] for p in tail if p["mate"] is None]
    gaps = [abs(p["score_cp"] - p["second_score_cp"]) for p in tail
            if p["mate"] is None and p["second_score_cp"] is not None]
    switches = sum(a["best_move"] != b["best_move"] and b["depth"] > 10
                   for a, b in zip(points, points[1:]))
    stable_depth = None
    if points:
        stable_depth = points[-1]["depth"]
        for p in reversed(points):
            if p["best_move"] != points[-1]["best_move"]:
                break
            stable_depth = p["depth"]
    return dict(score_volatility=max(scores)-min(scores) if len(scores) > 1 else None,
                score_stddev=statistics.pstdev(scores) if len(scores) > 1 else None,
                best_move_switches=switches, pv_stability_depth=stable_depth,
                critical_gap_stability=max(gaps)-min(gaps) if len(gaps)>1 else None,
                search_cost_ms=points[-1]["elapsed_ms"] if points else 0)


class Convergence:
    def __init__(self):
        self.points = []

    def feed(self, snapshot, info):
        lines = snapshot["top_lines"]
        if not lines or (self.points and snapshot["depth"] <= self.points[-1]["depth"]):
            return
        self.points.append(dict(depth=snapshot["depth"], score_cp=snapshot["cp"],
            mate=snapshot["mate"], best_move=snapshot["pv"][0],
            second_score_cp=lines[1]["cp"] if len(lines)>1 and lines[1]["mate"] is None else None,
            nodes=info.get("nodes"), elapsed_ms=round(info.get("time",0)*1000),
            hashfull=info.get("hashfull"), nps=info.get("nps")))

    def export(self):
        kept = [p for i,p in enumerate(self.points) if p["depth"]%2 == 0 or
                i == len(self.points)-1 or (i and p["best_move"] != self.points[i-1]["best_move"])]
        metrics = summarize(kept)
        metrics["best_move_switches"] = summarize(self.points)["best_move_switches"]
        metrics["pv_stability_depth"] = summarize(self.points)["pv_stability_depth"]
        return {"iterations":kept,"stability":metrics}


def needs_deeper(value):
    if value.get("mate") is not None or abs(value["cp"]) > 900:
        return False
    lines = value.get("top_lines", [])
    gap = abs(lines[0]["cp"]-lines[1]["cp"]) if len(lines)>1 else None
    s = value.get("stability", {})
    volatility = s.get("score_volatility")
    return not (volatility is not None and volatility < 15 and
                s.get("best_move_switches") == 0 and gap is not None and gap < 40)
