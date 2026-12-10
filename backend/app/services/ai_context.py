import json
from app.config import settings
from app.db.database import one, rows
from app.services import advanced_analytics
from app.services.analytics import PATTERNS
from app.services.sparring import catalog
from app.services.workspace import PUZZLES
from app.services.session_analytics import study_context


def build(game_id=None, motif=None, selection=None):
    selection = selection or {}
    data = {"profile": settings().model_dump(include={"username"}), "game": study_context(game_id) if game_id else None}
    data["reports"] = {key: p.report(settings().username, selection) for key, p in PATTERNS.items()}
    data["sessions"] = rows("SELECT id,title,kind,updated FROM studies ORDER BY updated DESC LIMIT 20")
    data["sparring"] = catalog()
    data["due"] = rows("SELECT external_id,fen,line,themes FROM puzzles WHERE source='custom' AND due<=datetime('now') LIMIT 20")
    data["phase_b"] = advanced_analytics.phase_b_context(settings().username, selection)
    if motif:
        data["motif"] = data["reports"].get(motif)
    return data


def move_facts(game_id, ply):
    row = one(
        """SELECT m.san,m.uci,m.fen,r.cp_before,r.mate_before,r.cp,r.mate,r.best,r.pv,r.top_lines,
           r.cpl_loss,r.loss,r.critical_gap_cp,r.allowed_motifs,r.missed_motifs
           FROM moves m JOIN reviews r USING(game_id,ply) WHERE m.game_id=? AND m.ply=?""",
        (game_id, ply),
    )
    if row:
        for key in ("pv", "top_lines", "allowed_motifs", "missed_motifs"):
            row[key] = json.loads(row[key])
    return row


def important_positions(game_id, limit=12):
    positions = rows(
        """SELECT m.ply,m.san,m.uci,m.fen,r.cp_before,r.mate_before,r.cp,r.mate,r.best,r.pv,
           r.top_lines,r.cpl_loss,r.loss,r.critical_gap_cp
           FROM moves m JOIN reviews r USING(game_id,ply) WHERE m.game_id=? ORDER BY m.ply""",
        (game_id,),
    )
    for row in positions:
        row["pv"] = json.loads(row["pv"])
        row["top_lines"] = json.loads(row["top_lines"])
        lines = row["top_lines"]
        gap = row["critical_gap_cp"]
        if gap is None and len(lines) > 1:
            a, b = lines[:2]
            if (a.get("mate") is None) != (b.get("mate") is None):
                gap = 1000
            else:
                gap = abs((a.get("cp") or 0) - (b.get("cp") or 0))
        row["criticality"] = (gap or 0) + row["cpl_loss"]
    positions.sort(key=lambda r: -r["criticality"])
    return positions[:limit]
