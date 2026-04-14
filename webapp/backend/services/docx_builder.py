"""Rebuild the .docx from an edited ProjectModel by reconstructing PageData."""
from __future__ import annotations

from pathlib import Path

from backend.config import DEFAULT_FONT
from backend.models.schemas import ProjectModel
from backend.services.project_manager import assets_dir, project_dir
from scan_to_docx import Line, PageData, Paragraph, build_docx


def _para_from_model(m) -> Paragraph:
    lines = [
        Line(
            text=l.text, x0=l.x0, y0=l.y0, x1=l.x1, y1=l.y1,
            font_size_pt=l.font_size_pt, bold=l.bold, italic=l.italic,
            color_hex=l.color_hex,
        )
        for l in m.lines
    ]
    return Paragraph(
        lines=lines,
        x0=m.x0, y0=m.y0, x1=m.x1, y1=m.y1,
        font_size_pt=m.font_size_pt, bold=m.bold, italic=m.italic,
        color_hex=m.color_hex, text=m.text,
    )


def render_docx(project: ProjectModel, out_path: Path, font_name: str = DEFAULT_FONT) -> Path:
    pages = []
    bg_root = assets_dir(project.project_id)
    for page in project.pages:
        # bg_image is like "assets/page_N_bg.png" — resolve to absolute.
        rel = page.bg_image.split("assets/", 1)[-1]
        pages.append(
            PageData(
                width_pt=page.width_pt,
                height_pt=page.height_pt,
                bg_image_path=bg_root / rel,
                paragraphs=[_para_from_model(p) for p in page.paragraphs],
            )
        )
    build_docx(pages, out_path, font_name)
    return out_path


def docx_output_path(project: ProjectModel) -> Path:
    safe = Path(project.pdf_filename).stem or project.project_id
    return project_dir(project.project_id) / f"{safe}_translated.docx"
