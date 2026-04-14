"""POST /api/translate — re-translate an existing project's paragraph text."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException
import asyncio  # noqa: F401

from backend.models.schemas import ProjectModel, TranslateRequest
from backend.services.project_manager import load_project, project_exists, save_project
from backend.services.translator import TranslationError, translate_project

router = APIRouter()


@router.post("/translate", response_model=ProjectModel)
async def translate(body: TranslateRequest):
    if not project_exists(body.project_id):
        raise HTTPException(404, "Project not found")
    project = load_project(body.project_id)

    def _run() -> ProjectModel:
        translate_project(project, body.source_lang, body.target_lang)
        save_project(project)
        return project

    try:
        return await asyncio.to_thread(_run)
    except TranslationError as e:
        raise HTTPException(502, f"Translation failed: {e}")
