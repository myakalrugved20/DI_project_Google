"""POST /api/upload — multipart PDF + language params → ProjectModel."""
from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from backend.models.schemas import ProjectModel, UploadResponse
from backend.services.extractor import extract_project
from backend.services.project_manager import (
    new_project_id,
    pdf_path,
    project_dir,
    save_project,
)
from backend.services.translator import translate_project

router = APIRouter()


@router.post("/upload", response_model=UploadResponse)
async def upload(
    file: UploadFile = File(...),
    source_lang: str = Form("auto"),
    target_lang: str = Form("en"),
):
    if not (file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(400, "Only PDF uploads are accepted.")
    project_id = new_project_id()
    project_dir(project_id)
    target_pdf = pdf_path(project_id)
    data = await file.read()
    target_pdf.write_bytes(data)

    def _run() -> ProjectModel:
        pages = extract_project(project_id)
        project = ProjectModel(
            project_id=project_id,
            pdf_filename=file.filename or "source.pdf",
            source_lang=source_lang,
            target_lang=target_lang,
            pages=pages,
        )
        if target_lang and target_lang.lower() != "none":
            # Translate paragraph text if target differs from source.
            if (source_lang or "auto") == "auto" or source_lang != target_lang:
                try:
                    translate_project(project, source_lang, target_lang)
                except Exception as e:
                    # Keep original text if translation fails.
                    print(f"[upload] translation failed: {e}")
        save_project(project)
        return project

    project = await asyncio.to_thread(_run)
    return project
