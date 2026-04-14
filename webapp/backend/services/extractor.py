"""Wraps scan_to_docx.extract_pages → list[PageModel] + persisted bg PNGs."""
from __future__ import annotations

from pathlib import Path
from typing import List

from backend.config import (
    DEFAULT_DPI,
    DEFAULT_FONT_SCALE,
    DOCAI_LOCATION,
    docai_resource_name,
)
from backend.models.schemas import LineModel, PageModel, ParagraphModel
from backend.services.project_manager import assets_dir, pdf_path
from scan_to_docx import PageData, extract_pages, get_client


def _para_to_model(page_idx: int, para_idx: int, para) -> ParagraphModel:
    lines = [
        LineModel(
            text=l.text,
            x0=l.x0, y0=l.y0, x1=l.x1, y1=l.y1,
            font_size_pt=l.font_size_pt,
            bold=l.bold, italic=l.italic, color_hex=l.color_hex,
        )
        for l in para.lines
    ]
    return ParagraphModel(
        id=f"p{page_idx}_b{para_idx}",
        text=para.text,
        x0=para.x0, y0=para.y0, x1=para.x1, y1=para.y1,
        font_size_pt=para.font_size_pt,
        bold=para.bold, italic=para.italic, color_hex=para.color_hex,
        lines=lines,
    )


def extract_project(project_id: str) -> List[PageModel]:
    """Run OCR + erase + cluster for the uploaded PDF and persist bg PNGs."""
    client = get_client(DOCAI_LOCATION)
    pdf = pdf_path(project_id)
    bg_dir = assets_dir(project_id)
    pages_data: list[PageData] = extract_pages(
        client=client,
        resource_name=docai_resource_name(),
        pdf_path=pdf,
        bg_out_dir=bg_dir,
        dpi=DEFAULT_DPI,
        font_scale=DEFAULT_FONT_SCALE,
        bg_name_prefix="page",
    )
    result: List[PageModel] = []
    for i, page in enumerate(pages_data):
        bg_rel = f"assets/{page.bg_image_path.name}"
        paras = [_para_to_model(i, j, p) for j, p in enumerate(page.paragraphs)]
        result.append(
            PageModel(
                page=i + 1,
                width_pt=page.width_pt,
                height_pt=page.height_pt,
                bg_image=bg_rel,
                paragraphs=paras,
            )
        )
    return result
