"""Pydantic schemas mirroring scan_to_docx dataclasses for JSON transport."""
from __future__ import annotations

from pydantic import BaseModel, Field
from typing import List, Optional


class LineModel(BaseModel):
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    font_size_pt: float
    bold: bool = False
    italic: bool = False
    color_hex: str = "000000"


class ParagraphModel(BaseModel):
    id: str
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    font_size_pt: float
    bold: bool = False
    italic: bool = False
    color_hex: str = "000000"
    lines: List[LineModel] = Field(default_factory=list)


class PageModel(BaseModel):
    page: int
    width_pt: float
    height_pt: float
    bg_image: str  # relative path like "assets/page_1_bg.png"
    paragraphs: List[ParagraphModel]


class ProjectModel(BaseModel):
    project_id: str
    pdf_filename: str
    source_lang: str = "auto"
    target_lang: str = "en"
    pages: List[PageModel]


class UploadResponse(ProjectModel):
    pass


class SaveLayoutRequest(BaseModel):
    project_id: str
    pages: List[PageModel]


class TranslateRequest(BaseModel):
    project_id: str
    source_lang: str = "auto"
    target_lang: str


class OkResponse(BaseModel):
    ok: bool = True
