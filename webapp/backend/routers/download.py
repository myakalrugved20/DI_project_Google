"""GET /api/download/{id} — rebuild .docx with latest edits and return it."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from backend.services.docx_builder import docx_output_path, render_docx
from backend.services.project_manager import load_project, project_exists

router = APIRouter()


@router.get("/download/{project_id}")
async def download(project_id: str):
    if not project_exists(project_id):
        raise HTTPException(404, "Project not found")
    project = load_project(project_id)
    out = docx_output_path(project)

    def _run():
        render_docx(project, out)
        return out

    path = await asyncio.to_thread(_run)
    return FileResponse(
        str(path),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=path.name,
    )
