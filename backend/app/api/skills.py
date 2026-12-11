from fastapi import APIRouter

from app.services import skill_graph

router = APIRouter(prefix="/skills", tags=["skills"])

@router.post("/rebuild")
def rebuild():
    return skill_graph.rebuild()

@router.get("/graph")
def graph():
    return skill_graph.graph()

@router.get("/{skill_id}")
def detail(skill_id: str):
    return skill_graph.detail(skill_id)
