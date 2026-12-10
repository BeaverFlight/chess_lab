from dataclasses import dataclass

from app.db.database import one, rows
from app.services.analytics import Evidence, query, selected_games


def study_context(game_id):
    game = one(
        "SELECT white,black,played,opening,eco,result,control,pgn FROM games WHERE id=?", (game_id,)
    )
    if not game:
        return None
    return {
        "game": game,
        "moves": rows(
            "SELECT ply,side,san,uci,clock,spent,label,cp,loss FROM moves JOIN reviews USING(game_id,ply) WHERE game_id=? ORDER BY ply",
            (game_id,),
        ),
    }


@dataclass
class Pattern:
    key: str
    where: str
    description: str
    tag: str = ""

    def report(self, username, filters):
        games = selected_games(filters, username)
        if not games:
            return {"motif": self.description, "count": 0, "lever": 0, "evidence": []}
        ids = ",".join(str(g["id"]) for g in games)
        mine = "white" if not filters.get("side") or filters["side"] == "white" else "black"
        report = Evidence(self.description, self.tag)
        for g in games:
            side = "white" if username.casefold() == g["white"].casefold() else "black"
            if filters.get("side") and side != filters["side"]:
                continue
            records = rows(
                f"""SELECT m.*,r.cp,r.mate,r.cp_before,r.mate_before,r.cpl_loss,r.strict_accuracy,r.loss,
                           r.is_competitive,r.is_top1,r.best,r.refutation_pv,r.top_lines
                    FROM moves m JOIN reviews r USING(game_id,ply)
                    WHERE m.game_id={g['id']} AND m.side='{side}' AND ({self.where}) ORDER BY ply"""
            )
            records = query.filter(records)
            if not records:
                continue
            result = ("1-0" if side == "white" else "0-1") == g["result"]
            report.add(records, not result)
        result = report.done()
        for item in result["evidence"]:
            item["game_id"] = g["id"] if item["game_id"] == -1 else item["game_id"]
        return result


PATTERNS = {
    "time": Pattern(
        "time", "m.clock < 30 AND r.loss >= 5", "Точность падает при < 30 секунд", "time"
    ),
    "blunder": Pattern("blunder", "r.loss >= 12", "Повторяющиеся крупные ошибки", "blunder"),
    "bishop": Pattern(
        "bishop", "m.piece IN ('B','b') AND r.cpl_loss >= 50", "Ошибки слоном", "bishop"
    ),
    "knight": Pattern(
        "knight", "m.piece IN ('N','n') AND r.cpl_loss >= 50", "Ошибки конём", "knight"
    ),
    "opening": Pattern(
        "opening", "m.phase = 'Дебют' AND r.loss >= 10", "Дебют: повторяющиеся потери", "opening"
    ),
    "pawn_endgame": Pattern(
        "pawn_endgame", "m.phase = 'Эндшпиль' AND r.cpl_loss >= 50 AND m.piece IN ('P','p')", "Пешечные эндшпили", "endgame"
    ),
    "rook_endgame": Pattern(
        "rook_endgame", "m.phase = 'Эндшпиль' AND r.cpl_loss >= 50 AND m.piece IN ('R','r')", "Ладейные эндшпили", "endgame"
    ),
    "queen_endgame": Pattern(
        "queen_endgame", "m.phase = 'Эндшпиль' AND r.cpl_loss >= 50 AND m.piece IN ('Q','q')", "Ферзевые эндшпили", "endgame"
    ),
    "bishop_endgame": Pattern(
        "bishop_endgame", "m.phase = 'Эндшпиль' AND r.cpl_loss >= 50 AND m.piece IN ('B','b')", "Слоновые эндшпили", "endgame"
    ),
    "knight_endgame": Pattern(
        "knight_endgame", "m.phase = 'Эндшпиль' AND r.cpl_loss >= 50 AND m.piece IN ('N','n')", "Коневые эндшпили", "endgame"
    ),
    "opposite_bishops": Pattern(
        "opposite_bishops", "m.phase = 'Эндшпиль' AND r.cpl_loss >= 50", "Эндшпиль с разноцветными слонами", "endgame"
    ),
    "hanging_piece": Pattern(
        "hanging_piece", "r.allowed_motifs LIKE '%Висящая фигура%'", "Подвисание фигур", "hanging"
    ),
    "material_advantage": Pattern(
        "material_advantage", "r.cp_before >= 250 AND r.loss >= 10", "Плохая реализация перевеса", "conversion"
    ),
    "conversion": Pattern(
        "conversion", "r.cp_before <= -250 AND r.loss >= 10", "Неоказание сопротивления в проигранной позиции", "defense"
    ),
    "overpressing": Pattern(
        "overpressing", "r.cp_before <= -100 AND r.loss >= 10", "Слишком агрессивная игра в худшей", "overpressing"
    ),
    "passive_defense": Pattern(
        "passive_defense", "r.cp_before >= 100 AND r.loss >= 10", "Пассивность в хорошей позиции", "passive"
    ),
    "attack_ignoring_threats": Pattern(
        "attack_ignoring_threats", "r.allowed_motifs LIKE '%Угроза после своей атаки%'", "Угрозы соперника", "threats"
    ),
    "discovered_attack": Pattern(
        "discovered_attack", "r.missed_motifs LIKE '%вскрытое нападение%'", "Вскрытое нападение", "discovered"
    ),
    "bad_exchange": Pattern(
        "bad_exchange", "r.is_bad_exchange=1", "Плохой размен", "exchange"
    ),
    "defensive_move": Pattern(
        "defensive_move", "r.missed_motifs LIKE '%Защитный ход%'", "Пропуск защитного хода", "defense"
    ),
}
