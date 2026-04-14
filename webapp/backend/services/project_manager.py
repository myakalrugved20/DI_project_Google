"""On-disk project layout: projects/{id}/{source.pdf, project.json, assets/page_N_bg.png}."""
from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Optional

from backend.config import PROJECTS_DIR
from backend.models.schemas import ProjectModel


def new_project_id() -> str:
    return uuid.uuid4().hex


def project_dir(project_id: str) -> Path:
    p = PROJECTS_DIR / project_id
    p.mkdir(parents=True, exist_ok=True)
    (p / "assets").mkdir(parents=True, exist_ok=True)
    return p


def project_json_path(project_id: str) -> Path:
    return project_dir(project_id) / "project.json"


def pdf_path(project_id: str, filename: Optional[str] = None) -> Path:
    # Stored as source.pdf regardless of original name.
    return project_dir(project_id) / "source.pdf"


def assets_dir(project_id: str) -> Path:
    return project_dir(project_id) / "assets"


def save_project(project: ProjectModel) -> None:
    project_json_path(project.project_id).write_text(
        project.model_dump_json(indent=2), encoding="utf-8"
    )


def load_project(project_id: str) -> ProjectModel:
    raw = project_json_path(project_id).read_text(encoding="utf-8")
    return ProjectModel(**json.loads(raw))


def project_exists(project_id: str) -> bool:
    return project_json_path(project_id).is_file()
