from typing import Literal
from fastapi import APIRouter
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel
from app.services import opening_intelligence as oi, ai_context

router = APIRouter(prefix="/openings")
Side = Literal["white","black"]
Quality = Literal["main","sideline","trap","bad"]


class NodePatch(BaseModel):
    label: str | None = None
    passport: dict | None = None


class EdgePatch(BaseModel):
    quality: Quality | None = None
    comment: str | None = None
    stop_rule: str | None = None


class Branch(BaseModel):
    move_uci: str
    quality: Quality = "main"


class PlanAnswer(BaseModel):
    plan: str
    move_uci: str


@router.get("/passports")
def passports(side: Side, category: str = ""):
    return oi.passports(side, category)


@router.get("/gaps")
def gaps(side: Side, category: str = ""):
    return oi.gaps(side, category)


@router.get("/recommendations")
def recommendations(side: Side):
    return oi.recommendations(side)


@router.get("/node")
def node(side: Side, fen: str):
    return oi.graph_node(side, fen)


@router.patch("/nodes/{node_id}")
def edit_node(node_id: int, body: NodePatch):
    return oi.edit_node(node_id, body.label, body.passport)


@router.patch("/edges/{edge_id}")
def edit_edge(edge_id: int, body: EdgePatch):
    return oi.edit_edge(edge_id, body.quality, body.comment, body.stop_rule)


@router.post("/nodes/{node_id}/branches")
def add_branch(node_id: int, body: Branch):
    return oi.add_branch(node_id, body.move_uci, body.quality)


@router.get("/tabiyas")
def tabiyas():
    return [{k:v for k,v in item.items() if k in ("slug","family_ru","label","passport","start_moves_uci")} for item in oi.seed_items("opening_passports")]


@router.post("/tabiyas/{slug}")
def import_tabiya(slug: str, side: Side):
    return oi.import_tabiya(slug, side)


@router.post("/nodes/{node_id}/generate-plan-drills")
def generate(node_id: int):
    return oi.generate_plan_drills(node_id)


@router.post("/plan-sessions/{session_id}/finish")
def finish(session_id: int, body: PlanAnswer):
    return oi.finish_plan(session_id, body.plan, body.move_uci)


@router.get("/context", response_class=PlainTextResponse)
def context(side: Side, category: str = "", preset: str = "repertoire", node_id: int | None = None, move_uci: str = ""):
    gaps = oi.gaps(side, category)
    if node_id is not None:
        gaps = [g for g in gaps if g["node_id"]==node_id and (not move_uci or g["move_uci"]==move_uci)]
        from app.db.database import rows
        for gap in gaps:
            gap["target_study_ids"]=[r["study_id"] for r in rows("""SELECT DISTINCT s.study_id FROM opening_graph_sources s JOIN opening_graph_edges e ON e.id=s.edge_id WHERE e.active=1 AND (e.from_node_id=? OR e.to_node_id=?)""",(node_id,node_id))]
    return "# Дебютная лаборатория\n" + ai_context.compact({
        "side":side,"passports":oi.passports(side,category),"gaps":gaps[:30],
        "task":"Предложи законные продолжения и планы, опираясь на примеры партий. Не выдумывай оценки движка."
    }) + ai_context.contract(preset)

@router.post("/catalog/{slug}")
def import_catalog(slug: str, side: Side):
    return oi.import_catalog(slug, side)


@router.post("/edges/{edge_id}/delete")
def delete(edge_id: int):
    return oi.delete_edge(edge_id)
