"""GET /api/project/{id}, POST /api/save-layout."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from backend.models.schemas import OkResponse, ProjectModel, SaveLayoutRequest
from backend.services.project_manager import load_project, project_exists, save_project

router = APIRouter()


@router.get("/project/{project_id}", response_model=ProjectModel)
def get_project(project_id: str):
    if not project_exists(project_id):
        raise HTTPException(404, "Project not found")
    return load_project(project_id)


@router.post("/save-layout", response_model=OkResponse)
def save_layout(body: SaveLayoutRequest):
    if not project_exists(body.project_id):
        raise HTTPException(404, "Project not found")
    project = load_project(body.project_id)
    project.pages = body.pages
    save_project(project)
    return OkResponse(ok=True)
