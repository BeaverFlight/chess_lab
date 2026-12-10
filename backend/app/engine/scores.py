from dataclasses import dataclass


@dataclass
class Mean:
    total: float = 0
    n: int = 0

    def add(self, value):
        self.total += value
        self.n += 1

    def value(self, places=2):
        return round(self.total / self.n, places) if self.n else None


class Scores:
    def __init__(self):
        self.strict = Mean()
        self.practical = Mean()
        self.combat = Mean()
        self.finishing = Mean()
        self.cpl = Mean()
        self.top = Mean()

    def add(self, m):
        if m["cp_before"] is None:
            return
        self.strict.add(m["strict_accuracy"])
        self.practical.add(m["accuracy"])
        self.cpl.add(m["cpl_loss"])
        self.top.add(100 * m["is_top1"])
        if m["is_competitive"]:
            self.combat.add(m["strict_accuracy"])
        if m["cp_before"] * (1 if m["side"] == "white" else -1) > 300:
            self.finishing.add(m["strict_accuracy"])

    def result(self):
        return dict(
            strict_accuracy=self.strict.value(),
            practical_accuracy=self.practical.value(),
            combat_accuracy=self.combat.value(),
            finishing_accuracy=self.finishing.value(),
            acpl=self.cpl.value(),
            top1_rate=self.top.value(),
        )


def summary(moves):
    scores = Scores()
    for move in moves:
        scores.add(move)
    return scores.result()
