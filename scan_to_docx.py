"""Scanned PDF -> visually-identical editable .docx via Google Document AI.

Pipeline per page:
  1. Document AI Document OCR  -> tokens, lines, font style, coordinates.
  2. PyMuPDF                    -> rasterize page to an RGB image.
  3. Pillow                     -> erase text by painting token bboxes with
                                   the sampled surrounding background color.
  4. python-docx + raw OOXML   -> erased page image as a full-page background
                                   picture (behindDoc=1) + one absolutely-
                                   positioned paragraph frame per OCR-line
                                   cluster on top.

Env var fallbacks: DOCAI_PROJECT_ID, DOCAI_LOCATION, DOCAI_PROCESSOR_ID,
GOOGLE_APPLICATION_CREDENTIALS. Values are also loaded from a `.env` file
next to this script (KEY=VALUE per line) if present.
"""

from __future__ import annotations

import argparse
import html
import os
import statistics
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable


def load_dotenv(path: Path) -> None:
    """Minimal .env loader: KEY=VALUE per line, # comments, optional quotes.

    Does not overwrite values already present in os.environ.
    """
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


load_dotenv(Path(__file__).resolve().parent / ".env")


import fitz  # PyMuPDF  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from docx import Document  # noqa: E402
from docx.oxml.ns import qn  # noqa: E402
from docx.shared import Emu  # noqa: E402
from google.api_core.client_options import ClientOptions  # noqa: E402
from google.api_core.exceptions import InvalidArgument  # noqa: E402
from google.cloud import documentai  # noqa: E402
from google.cloud import vision  # noqa: E402
from lxml import etree  # noqa: E402


# ---------------------------------------------------------------------------
# Tunables
# ---------------------------------------------------------------------------

RENDER_DPI = 200
OCR_DPI = 400  # higher-res raster sent to Document AI; improves recognition of
               # thin/outlined glyphs (e.g. Type3 vector-outlined fonts) that
               # fail at RENDER_DPI. Background PNG still uses RENDER_DPI.
FONT_SIZE_TOL = 0.72       # min/max font-size ratio to stay in the same cluster
LINE_GAP_FACTOR = 1.4      # max vertical gap between lines as multiple of own line height
LEFT_ALIGN_FACTOR = 0.6    # max left-edge drift as multiple of font size (pt).
                           # Tight — two lines only cluster if their x0 values
                           # agree within ~0.6× font-size. Looser values let
                           # headings absorb indented body/labels below.
ERASE_PAD_PX = 2
DEFAULT_FONT = "Times New Roman"
DEFAULT_FONT_SIZE_PT = 11.0
# Multiplier applied to the max per-line token bbox height (pt) to get the
# Word font size. 1.0 means "bbox height IS the rendered font size". Tune via
# --font-scale if Word renders too big or too small vs. the original.
FONT_SIZE_FROM_BBOX = 1.0
# Clamp the geometric estimate to a sane range; anything outside falls back
# to OCR style_info.font_size, then to DEFAULT_FONT_SIZE_PT.
FONT_SIZE_MIN_PT = 4.0
FONT_SIZE_MAX_PT = 96.0


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------


@dataclass
class Line:
    text: str
    x0: float  # normalized 0..1
    y0: float
    x1: float
    y1: float
    font_size_pt: float
    bold: bool
    italic: bool
    color_hex: str


@dataclass
class Paragraph:
    lines: list = field(default_factory=list)
    x0: float = 1.0
    y0: float = 1.0
    x1: float = 0.0
    y1: float = 0.0
    font_size_pt: float = DEFAULT_FONT_SIZE_PT
    bold: bool = False
    italic: bool = False
    color_hex: str = "000000"
    text: str = ""


@dataclass
class PageData:
    width_pt: float
    height_pt: float
    bg_image_path: Path
    paragraphs: list


# ---------------------------------------------------------------------------
# Document AI
# ---------------------------------------------------------------------------


def get_client(location: str) -> documentai.DocumentProcessorServiceClient:
    endpoint = f"{location}-documentai.googleapis.com"
    return documentai.DocumentProcessorServiceClient(
        client_options=ClientOptions(api_endpoint=endpoint)
    )


def process_image_ocr(
    client: documentai.DocumentProcessorServiceClient,
    resource_name: str,
    image: Image.Image,
) -> documentai.Document:
    """OCR a single rasterized page image. Sending the PyMuPDF raster (instead
    of the PDF itself) guarantees Document AI sees the exact same pixels we
    erase, so nothing visible in the background can escape token detection
    (e.g. text on optional-content layers, annotations, or form XObjects that
    Google's server-side PDF renderer skips)."""
    import io

    buf = io.BytesIO()
    image.save(buf, format="PNG")
    raw_document = documentai.RawDocument(
        content=buf.getvalue(), mime_type="image/png"
    )
    process_options = documentai.ProcessOptions(
        ocr_config=documentai.OcrConfig(
            premium_features=documentai.OcrConfig.PremiumFeatures(
                compute_style_info=True,
            ),
        ),
    )
    request = documentai.ProcessRequest(
        name=resource_name,
        raw_document=raw_document,
        process_options=process_options,
    )
    result = client.process_document(request=request)
    return result.document


# ---------------------------------------------------------------------------
# PDF rasterization
# ---------------------------------------------------------------------------


def extract_image_rects(pdf_path: Path) -> list[list[tuple[float, float, float, float]]]:
    """Per page, return normalized [0..1] bboxes of embedded raster images
    (logos, stamps, photos). OCR tokens whose centers fall inside these are
    skipped — we leave the image intact in the background so the logo stays
    visible and its internal text doesn't leak into the editor."""
    per_page: list[list[tuple[float, float, float, float]]] = []
    doc = fitz.open(str(pdf_path))
    try:
        for page in doc:
            W = float(page.rect.width) or 1.0
            H = float(page.rect.height) or 1.0
            rects: list[tuple[float, float, float, float]] = []
            seen_xrefs: set[int] = set()
            for info in page.get_images(full=True):
                xref = info[0]
                if xref in seen_xrefs:
                    continue
                seen_xrefs.add(xref)
                try:
                    for r in page.get_image_rects(xref):
                        rx0n, ry0n = r.x0 / W, r.y0 / H
                        rx1n, ry1n = r.x1 / W, r.y1 / H
                        w_norm = max(0.0, rx1n - rx0n)
                        h_norm = max(0.0, ry1n - ry0n)
                        area = w_norm * h_norm
                        # Real logos are small. Reject rects big enough to
                        # plausibly cover body text: full-page scans, wide
                        # banners, tall blocks, or just generally large.
                        if w_norm > 0.4 or h_norm > 0.15 or area > 0.10:
                            continue
                        rects.append((rx0n, ry0n, rx1n, ry1n))
                except Exception:
                    continue
            per_page.append(rects)
    finally:
        doc.close()
    return per_page


def extract_vector_cluster_rects(
    pdf_path: Path,
    min_paths: int = 5,
    merge_gap_pt: float = 14.0,
) -> list[list[tuple[float, float, float, float]]]:
    """Per page, find rects where vector drawings cluster densely (signatures,
    inline logos that were flattened to paths). Groups drawings whose bboxes
    lie within `merge_gap_pt` of each other; returns clusters with at least
    `min_paths` drawing paths. A single divider line won't qualify — only
    glyph-dense regions like cursive signatures."""
    per_page: list[list[tuple[float, float, float, float]]] = []
    doc = fitz.open(str(pdf_path))
    try:
        for page in doc:
            W = float(page.rect.width) or 1.0
            H = float(page.rect.height) or 1.0
            try:
                drawings = page.get_drawings()
            except Exception:
                drawings = []
            raw: list[list[float]] = []
            for d in drawings:
                r = d.get("rect") if isinstance(d, dict) else None
                if r is None or r.width <= 0 or r.height <= 0:
                    continue
                raw.append([float(r.x0), float(r.y0), float(r.x1), float(r.y1), 1])
            # Greedy merge: grow each cluster by absorbing nearby rects.
            clusters: list[list[float]] = []
            for rec in raw:
                merged = False
                for c in clusters:
                    if (
                        rec[0] <= c[2] + merge_gap_pt
                        and rec[2] >= c[0] - merge_gap_pt
                        and rec[1] <= c[3] + merge_gap_pt
                        and rec[3] >= c[1] - merge_gap_pt
                    ):
                        c[0] = min(c[0], rec[0])
                        c[1] = min(c[1], rec[1])
                        c[2] = max(c[2], rec[2])
                        c[3] = max(c[3], rec[3])
                        c[4] += rec[4]
                        merged = True
                        break
                if not merged:
                    clusters.append(list(rec))
            # Iterate once more to combine clusters that grew into neighbors.
            changed = True
            while changed:
                changed = False
                i = 0
                while i < len(clusters):
                    j = i + 1
                    while j < len(clusters):
                        a, b = clusters[i], clusters[j]
                        if (
                            a[0] <= b[2] + merge_gap_pt
                            and a[2] >= b[0] - merge_gap_pt
                            and a[1] <= b[3] + merge_gap_pt
                            and a[3] >= b[1] - merge_gap_pt
                        ):
                            a[0] = min(a[0], b[0]); a[1] = min(a[1], b[1])
                            a[2] = max(a[2], b[2]); a[3] = max(a[3], b[3])
                            a[4] += b[4]
                            clusters.pop(j)
                            changed = True
                        else:
                            j += 1
                    i += 1
            rects: list[tuple[float, float, float, float]] = []
            for c in clusters:
                if c[4] >= min_paths:
                    rects.append((c[0] / W, c[1] / H, c[2] / W, c[3] / H))
            per_page.append(rects)
    finally:
        doc.close()
    return per_page


def rasterize_pdf(pdf_path: Path, dpi: int):
    """Return list of (PIL.Image RGB, width_pt, height_pt) per page."""
    pages = []
    doc = fitz.open(str(pdf_path))
    try:
        zoom = dpi / 72.0
        matrix = fitz.Matrix(zoom, zoom)
        for page in doc:
            pix = page.get_pixmap(matrix=matrix, alpha=False)
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            pages.append((img, float(page.rect.width), float(page.rect.height)))
    finally:
        doc.close()
    return pages


# ---------------------------------------------------------------------------
# OCR response -> Line list
# ---------------------------------------------------------------------------


def _bbox_from_vertices(vertices) -> tuple[float, float, float, float] | None:
    """Axis-aligned (x0,y0,x1,y1) from normalized_vertices, or None if rotated."""
    if not vertices or len(vertices) < 4:
        return None
    xs = [float(getattr(v, "x", 0.0) or 0.0) for v in vertices]
    ys = [float(getattr(v, "y", 0.0) or 0.0) for v in vertices]
    x0, x1 = min(xs), max(xs)
    y0, y1 = min(ys), max(ys)
    # Rotation check: for an axis-aligned quad, the two x-values should each
    # appear twice and same for y (within a small tolerance).
    width = x1 - x0
    height = y1 - y0
    if width <= 0 or height <= 0:
        return None
    tol = 0.02  # 2% of page
    rotated = False
    for v in vertices:
        vx = float(getattr(v, "x", 0.0) or 0.0)
        vy = float(getattr(v, "y", 0.0) or 0.0)
        if min(abs(vx - x0), abs(vx - x1)) > tol * max(width, 0.01):
            rotated = True
            break
        if min(abs(vy - y0), abs(vy - y1)) > tol * max(height, 0.01):
            rotated = True
            break
    if rotated:
        return None
    return x0, y0, x1, y1


def _text_from_anchor(doc_text: str, text_anchor) -> str:
    if not text_anchor:
        return ""
    segments = getattr(text_anchor, "text_segments", None) or []
    parts = []
    for seg in segments:
        start = int(getattr(seg, "start_index", 0) or 0)
        end = int(getattr(seg, "end_index", 0) or 0)
        parts.append(doc_text[start:end])
    return "".join(parts)


def _anchor_span(text_anchor) -> tuple[int, int] | None:
    if not text_anchor:
        return None
    segments = getattr(text_anchor, "text_segments", None) or []
    if not segments:
        return None
    starts = [int(getattr(s, "start_index", 0) or 0) for s in segments]
    ends = [int(getattr(s, "end_index", 0) or 0) for s in segments]
    return min(starts), max(ends)


def _color_to_hex(color) -> str:
    if color is None:
        return "000000"
    r = int(round(float(getattr(color, "red", 0.0) or 0.0) * 255))
    g = int(round(float(getattr(color, "green", 0.0) or 0.0) * 255))
    b = int(round(float(getattr(color, "blue", 0.0) or 0.0) * 255))
    r, g, b = (max(0, min(255, c)) for c in (r, g, b))
    return f"{r:02X}{g:02X}{b:02X}"


def _tokens_inside(page, line_span: tuple[int, int]) -> list:
    lo, hi = line_span
    out = []
    for tok in getattr(page, "tokens", None) or []:
        span = _anchor_span(getattr(tok.layout, "text_anchor", None))
        if span is None:
            continue
        if span[0] >= lo and span[1] <= hi:
            out.append(tok)
    return out


def _line_style_from_tokens(
    tokens, page_h_pt: float, font_scale: float
) -> tuple[float, bool, bool, str]:
    """Infer font size, bold/italic, and color for a single OCR line.

    Font size is derived geometrically from the **tallest** token bounding
    box on the line (tall tokens like "bhkfl" span from ascender to
    descender and are the closest match to the font's em body). This is
    more reliable on scanned documents than OCR's `style_info.font_size`.
    OCR style metadata is still used for bold/italic/color and as a
    fallback when geometry is unusable.
    """
    bbox_heights_pt: list[float] = []
    metadata_sizes: list[float] = []
    bolds = 0
    italics = 0
    colors: list[str] = []
    for tok in tokens:
        # Geometric size: token bbox height in points.
        verts = getattr(tok.layout.bounding_poly, "normalized_vertices", None)
        tbox = _bbox_from_vertices(verts)
        if tbox is not None:
            h_pt = (tbox[3] - tbox[1]) * page_h_pt
            if FONT_SIZE_MIN_PT <= h_pt <= FONT_SIZE_MAX_PT:
                bbox_heights_pt.append(h_pt)
        # Metadata: OCR's own estimates (bold/italic/color + fallback size).
        info = getattr(tok, "style_info", None)
        if info is not None:
            fs = getattr(info, "font_size", 0.0) or 0.0
            if fs and fs > 0:
                metadata_sizes.append(float(fs))
            if getattr(info, "bold", False):
                bolds += 1
            if getattr(info, "italic", False):
                italics += 1
            col = getattr(info, "text_color", None)
            if col is not None:
                colors.append(_color_to_hex(col))
    n = max(len(tokens), 1)
    bold = bolds * 2 >= n
    italic = italics * 2 >= n
    color_hex = max(set(colors), key=colors.count) if colors else "000000"

    if bbox_heights_pt:
        font_size_pt = max(bbox_heights_pt) * font_scale
    elif metadata_sizes:
        font_size_pt = statistics.median(metadata_sizes)
    else:
        font_size_pt = DEFAULT_FONT_SIZE_PT
    # Final clamp in case scaling overshoots.
    font_size_pt = max(FONT_SIZE_MIN_PT, min(FONT_SIZE_MAX_PT, font_size_pt))
    return font_size_pt, bold, italic, color_hex


def _vision_words_in_bbox(vision_words: list[dict], bbox) -> list[dict]:
    """Vision words whose bbox center falls inside the given normalized bbox,
    sorted left-to-right for natural reading order."""
    bx0, by0, bx1, by1 = bbox
    inside: list[dict] = []
    for w in vision_words:
        cx = (w["x0"] + w["x1"]) / 2.0
        cy = (w["y0"] + w["y1"]) / 2.0
        if bx0 <= cx <= bx1 and by0 <= cy <= by1:
            inside.append(w)
    inside.sort(key=lambda w: w["x0"])
    return inside


def extract_lines_for_page(
    doc: documentai.Document,
    page_index: int,
    page_h_pt: float,
    font_scale: float,
    vision_words: list[dict] | None = None,
) -> tuple[list[Line], int, list[tuple[float, float, float, float]]]:
    """Build Line objects from DocAI's layout-aware `page.lines` structure.
    DocAI owns the line bbox + style; Vision (when supplied) provides text
    content for lines whose DocAI tokens couldn't be decoded (broken
    ToUnicode maps, Type3 outline fonts, etc.).

    Returns (lines, skipped_rotated_count, docai_line_bboxes). The third
    value lets the caller gap-fill Vision words that landed in no DocAI line.
    """
    page = doc.pages[page_index]
    doc_text = doc.text or ""
    vision_words = vision_words or []
    lines: list[Line] = []
    skipped_rotated = 0
    docai_line_bboxes: list[tuple[float, float, float, float]] = []
    for line in getattr(page, "lines", None) or []:
        bbox = _bbox_from_vertices(
            getattr(line.layout.bounding_poly, "normalized_vertices", None)
        )
        if bbox is None:
            skipped_rotated += 1
            continue
        docai_line_bboxes.append(bbox)
        span = _anchor_span(getattr(line.layout, "text_anchor", None))
        tokens = _tokens_inside(page, span) if span else []

        docai_text = _text_from_anchor(
            doc_text, getattr(line.layout, "text_anchor", None)
        ).strip("\r\n").rstrip()

        # Split a DocAI line into sub-lines whenever Vision words inside it
        # cluster into multiple y-bands. DocAI sometimes lumps two tightly
        # spaced visual lines into one `page.lines` entry, which we'd
        # otherwise emit as a single Line with concatenated text.
        vwords_in_line = _vision_words_in_bbox(vision_words, bbox)
        sublines_vwords = _group_words_by_y_rows(vwords_in_line, page_h_pt)

        if len(sublines_vwords) > 1:
            # Multi-row case: emit one Line per y-band using Vision text.
            for row_words in sublines_vwords:
                if not row_words:
                    continue
                rx0 = min(w["x0"] for w in row_words)
                ry0 = min(w["y0"] for w in row_words)
                rx1 = max(w["x1"] for w in row_words)
                ry1 = max(w["y1"] for w in row_words)
                row_text = " ".join(w["text"] for w in sorted(row_words, key=lambda w: w["x0"]))
                # Style: DocAI tokens whose center falls in this sub-bbox.
                sub_tokens = [
                    t for t in tokens
                    if _bbox_from_vertices(
                        getattr(t.layout.bounding_poly, "normalized_vertices", None)
                    ) and _center_in(
                        _bbox_from_vertices(
                            getattr(t.layout.bounding_poly, "normalized_vertices", None)
                        ),
                        (rx0, ry0, rx1, ry1),
                    )
                ]
                fs, b, it, col = _line_style_from_tokens(
                    sub_tokens or tokens, page_h_pt, font_scale
                )
                lines.append(
                    Line(
                        text=row_text, x0=rx0, y0=ry0, x1=rx1, y1=ry1,
                        font_size_pt=fs, bold=b, italic=it, color_hex=col,
                    )
                )
            continue

        # Single-row (normal) case: DocAI text wins if every token decoded.
        all_tokens_decoded = bool(tokens) and all(
            _text_from_anchor(doc_text, getattr(t.layout, "text_anchor", None)).strip()
            for t in tokens
        )
        if all_tokens_decoded and docai_text:
            text = docai_text
        else:
            if vwords_in_line:
                text = " ".join(
                    w["text"] for w in sorted(vwords_in_line, key=lambda w: w["x0"])
                )
            else:
                text = docai_text

        if not text:
            continue

        font_size_pt, bold, italic, color_hex = _line_style_from_tokens(
            tokens, page_h_pt, font_scale
        )
        lines.append(
            Line(
                text=text,
                x0=bbox[0],
                y0=bbox[1],
                x1=bbox[2],
                y1=bbox[3],
                font_size_pt=font_size_pt,
                bold=bold,
                italic=italic,
                color_hex=color_hex,
            )
        )
    return lines, skipped_rotated, docai_line_bboxes


def _center_in(inner, outer) -> bool:
    ix0, iy0, ix1, iy1 = inner
    ox0, oy0, ox1, oy1 = outer
    cx = (ix0 + ix1) / 2.0
    cy = (iy0 + iy1) / 2.0
    return ox0 <= cx <= ox1 and oy0 <= cy <= oy1


def _group_words_by_y_rows(
    words: list[dict], page_h_pt: float
) -> list[list[dict]]:
    """Group Vision words into visual rows by y-center. Two words belong to
    the same row if their y-centers differ by less than half the shorter
    word's height. Returns rows sorted top-to-bottom."""
    if not words:
        return []
    rows: list[list[dict]] = []
    for w in sorted(words, key=lambda w: (w["y0"] + w["y1"]) / 2.0):
        cy = (w["y0"] + w["y1"]) / 2.0
        h = max(w["y1"] - w["y0"], 1e-6)
        placed = False
        for row in rows:
            rw = row[-1]
            rcy = (rw["y0"] + rw["y1"]) / 2.0
            rh = max(rw["y1"] - rw["y0"], 1e-6)
            threshold = 0.5 * min(h, rh)
            if abs(cy - rcy) <= threshold:
                row.append(w)
                placed = True
                break
        if not placed:
            rows.append([w])
    return rows


# ---------------------------------------------------------------------------
# Line clustering -> paragraphs
# ---------------------------------------------------------------------------


def cluster_lines(lines: list[Line], page_w_pt: float, page_h_pt: float) -> list[Paragraph]:
    """Group lines into paragraphs based on visual proximity and font-size
    similarity. Intentionally does NOT split on bold/italic differences —
    emphasis within a paragraph is common and must not fragment the box."""
    if not lines:
        return []
    lines_sorted = sorted(lines, key=lambda l: (l.y0, l.x0))
    clusters: list[list[Line]] = [[lines_sorted[0]]]
    for line in lines_sorted[1:]:
        prev = clusters[-1][-1]
        cluster_min_x = min(l.x0 for l in clusters[-1])
        cluster_max_x = max(l.x1 for l in clusters[-1])

        # Font size similarity (loose — OCR size detection is noisy on scans).
        ratio = min(line.font_size_pt, prev.font_size_pt) / max(
            line.font_size_pt, prev.font_size_pt, 0.01
        )
        same_size = ratio >= FONT_SIZE_TOL

        # Vertical gap relative to the taller of the two line heights — more
        # reliable than font-size-based thresholds because the line bounding
        # box height comes directly from OCR geometry, not OCR style detection.
        prev_h_pt = max((prev.y1 - prev.y0) * page_h_pt, 1.0)
        line_h_pt = max((line.y1 - line.y0) * page_h_pt, 1.0)
        line_height_pt = max(prev_h_pt, line_h_pt)
        gap_pt = (line.y0 - prev.y1) * page_h_pt
        close_enough = gap_pt <= line_height_pt * LINE_GAP_FACTOR

        # Horizontal continuity: both edges must roughly match the cluster's
        # current min-x0. Using `|line.x0 - cluster_min_x0| <= tol` prevents
        # a wide heading from absorbing indented lines below simply because
        # they fall inside the heading's horizontal span.
        line_left_pt = line.x0 * page_w_pt
        cluster_left_pt = cluster_min_x * page_w_pt
        indent_tol_pt = prev.font_size_pt * LEFT_ALIGN_FACTOR
        within_band = abs(line_left_pt - cluster_left_pt) <= indent_tol_pt

        if same_size and close_enough and within_band:
            clusters[-1].append(line)
        else:
            clusters.append([line])

    paragraphs: list[Paragraph] = []
    for group in clusters:
        x0 = min(l.x0 for l in group)
        y0 = min(l.y0 for l in group)
        x1 = max(l.x1 for l in group)
        y1 = max(l.y1 for l in group)
        sizes = [l.font_size_pt for l in group]
        bolds = sum(1 for l in group if l.bold)
        italics = sum(1 for l in group if l.italic)
        colors = [l.color_hex for l in group]
        p = Paragraph(
            lines=group,
            x0=x0,
            y0=y0,
            x1=x1,
            y1=y1,
            font_size_pt=statistics.median(sizes),
            bold=bolds * 2 >= len(group),
            italic=italics * 2 >= len(group),
            color_hex=max(set(colors), key=colors.count),
            text="\n".join(l.text for l in group),
        )
        paragraphs.append(p)
    return paragraphs


# ---------------------------------------------------------------------------
# Text erasure on rasterized page
# ---------------------------------------------------------------------------


def _sample_border_color(image: Image.Image, bbox_px: tuple[int, int, int, int]) -> tuple[int, int, int]:
    x0, y0, x1, y1 = bbox_px
    W, H = image.size
    strip = 3
    samples: list[tuple[int, int, int]] = []

    def collect(region_bbox: tuple[int, int, int, int]) -> None:
        rx0, ry0, rx1, ry1 = region_bbox
        rx0 = max(0, rx0)
        ry0 = max(0, ry0)
        rx1 = min(W, rx1)
        ry1 = min(H, ry1)
        if rx1 <= rx0 or ry1 <= ry0:
            return
        crop = image.crop((rx0, ry0, rx1, ry1))
        small = crop.resize((max(1, crop.width // 4), max(1, crop.height // 4)))
        for px in small.getdata():
            if isinstance(px, tuple):
                samples.append(px[:3])
            else:
                samples.append((px, px, px))

    collect((x0 - strip, y0 - strip, x1 + strip, y0))        # top
    collect((x0 - strip, y1, x1 + strip, y1 + strip))        # bottom
    collect((x0 - strip, y0, x0, y1))                        # left
    collect((x1, y0, x1 + strip, y1))                        # right

    if not samples:
        return (255, 255, 255)
    reds = sorted(s[0] for s in samples)
    greens = sorted(s[1] for s in samples)
    blues = sorted(s[2] for s in samples)
    mid = len(samples) // 2
    return (reds[mid], greens[mid], blues[mid])


def erase_bboxes(image: Image.Image, bboxes_norm) -> Image.Image:
    """Paint over each normalized (x0,y0,x1,y1) bbox with a sampled border
    color. Takes bboxes directly so callers can merge tokens from multiple
    OCR engines (Document AI + Vision gap-fill) into a single erase pass."""
    out = image.copy()
    draw = ImageDraw.Draw(out)
    W, H = out.size
    for bbox in bboxes_norm:
        if bbox is None:
            continue
        x0 = int(bbox[0] * W) - ERASE_PAD_PX
        y0 = int(bbox[1] * H) - ERASE_PAD_PX
        x1 = int(bbox[2] * W) + ERASE_PAD_PX
        y1 = int(bbox[3] * H) + ERASE_PAD_PX
        x0 = max(0, x0)
        y0 = max(0, y0)
        x1 = min(W, x1)
        y1 = min(H, y1)
        if x1 <= x0 or y1 <= y0:
            continue
        fill = _sample_border_color(out, (x0, y0, x1, y1))
        draw.rectangle([x0, y0, x1, y1], fill=fill)
    return out


def _docai_erase_bboxes(page_obj) -> list:
    """All token bboxes for erasing (text-less tokens included)."""
    out = []
    if page_obj is None:
        return out
    for tok in getattr(page_obj, "tokens", None) or []:
        bbox = _bbox_from_vertices(
            getattr(tok.layout.bounding_poly, "normalized_vertices", None)
        )
        if bbox is not None:
            out.append(bbox)
    return out


# ---------------------------------------------------------------------------
# Vision gap-fill OCR
# ---------------------------------------------------------------------------


_VISION_CLIENT: "vision.ImageAnnotatorClient | None" = None


def _vision_client() -> "vision.ImageAnnotatorClient":
    global _VISION_CLIENT
    if _VISION_CLIENT is None:
        _VISION_CLIENT = vision.ImageAnnotatorClient()
    return _VISION_CLIENT


def vision_detect_words(image: Image.Image) -> list[dict]:
    """Run Vision `document_text_detection` on the image and return a list of
    word dicts: {text, x0, y0, x1, y1} with coords normalized 0..1."""
    import io

    buf = io.BytesIO()
    image.save(buf, format="PNG")
    vimg = vision.Image(content=buf.getvalue())
    resp = _vision_client().document_text_detection(image=vimg)
    if resp.error.message:
        return []
    W, H = image.size
    words: list[dict] = []
    for page in resp.full_text_annotation.pages:
        for block in page.blocks:
            for paragraph in block.paragraphs:
                for word in paragraph.words:
                    text = "".join(s.text for s in word.symbols)
                    if not text.strip():
                        continue
                    verts = word.bounding_box.vertices
                    if not verts or len(verts) < 4:
                        continue
                    xs = [float(getattr(v, "x", 0) or 0) for v in verts]
                    ys = [float(getattr(v, "y", 0) or 0) for v in verts]
                    x0, x1 = min(xs) / W, max(xs) / W
                    y0, y1 = min(ys) / H, max(ys) / H
                    if x1 <= x0 or y1 <= y0:
                        continue
                    words.append(
                        {"text": text, "x0": x0, "y0": y0, "x1": x1, "y1": y1}
                    )
    return words


def _iou(a, b) -> float:
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    ix0 = max(ax0, bx0)
    iy0 = max(ay0, by0)
    ix1 = min(ax1, bx1)
    iy1 = min(ay1, by1)
    if ix1 <= ix0 or iy1 <= iy0:
        return 0.0
    inter = (ix1 - ix0) * (iy1 - iy0)
    area_a = (ax1 - ax0) * (ay1 - ay0)
    area_b = (bx1 - bx0) * (by1 - by0)
    return inter / max(area_a + area_b - inter, 1e-9)


def _bbox_center_in_rects(
    bbox: tuple[float, float, float, float],
    rects: list[tuple[float, float, float, float]],
) -> bool:
    cx = (bbox[0] + bbox[2]) / 2.0
    cy = (bbox[1] + bbox[3]) / 2.0
    for rx0, ry0, rx1, ry1 in rects:
        if rx0 <= cx <= rx1 and ry0 <= cy <= ry1:
            return True
    return False


def _vision_words_outside_lines(
    vision_words: list[dict],
    docai_line_bboxes: list[tuple[float, float, float, float]],
) -> list[dict]:
    """Vision words whose center sits in no DocAI line bbox. These are regions
    DocAI's line detector missed entirely (sparse pages, annotations, stamps)
    and get emitted as standalone Lines so their text isn't lost."""
    out: list[dict] = []
    for w in vision_words:
        cx = (w["x0"] + w["x1"]) / 2.0
        cy = (w["y0"] + w["y1"]) / 2.0
        covered = False
        for bx0, by0, bx1, by1 in docai_line_bboxes:
            if bx0 <= cx <= bx1 and by0 <= cy <= by1:
                covered = True
                break
        if not covered:
            out.append(w)
    return out


# ---------------------------------------------------------------------------
# OOXML building
# ---------------------------------------------------------------------------


W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
WP_NS = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
PIC_NS = "http://schemas.openxmlformats.org/drawingml/2006/picture"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"

NS_DECL = (
    f'xmlns:w="{W_NS}" xmlns:wp="{WP_NS}" xmlns:a="{A_NS}" '
    f'xmlns:pic="{PIC_NS}" xmlns:r="{R_NS}"'
)


def _pt_to_twips(pt: float) -> int:
    return int(round(pt * 20))


def _pt_to_emu(pt: float) -> int:
    return int(round(pt * 12700))


def make_background_picture_p(rid: str, pic_id: int, page_w_pt: float, page_h_pt: float):
    cx = _pt_to_emu(page_w_pt)
    cy = _pt_to_emu(page_h_pt)
    xml = f"""<w:p {NS_DECL}>
  <w:r>
    <w:drawing>
      <wp:anchor distT="0" distB="0" distL="0" distR="0"
                 simplePos="0" relativeHeight="1"
                 behindDoc="1" locked="0" layoutInCell="1" allowOverlap="1">
        <wp:simplePos x="0" y="0"/>
        <wp:positionH relativeFrom="page"><wp:posOffset>0</wp:posOffset></wp:positionH>
        <wp:positionV relativeFrom="page"><wp:posOffset>0</wp:posOffset></wp:positionV>
        <wp:extent cx="{cx}" cy="{cy}"/>
        <wp:effectExtent l="0" t="0" r="0" b="0"/>
        <wp:wrapNone/>
        <wp:docPr id="{pic_id}" name="bg_page_{pic_id}"/>
        <wp:cNvGraphicFramePr/>
        <a:graphic>
          <a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">
            <pic:pic>
              <pic:nvPicPr>
                <pic:cNvPr id="{pic_id}" name="bg_page_{pic_id}"/>
                <pic:cNvPicPr/>
              </pic:nvPicPr>
              <pic:blipFill>
                <a:blip r:embed="{rid}"/>
                <a:stretch><a:fillRect/></a:stretch>
              </pic:blipFill>
              <pic:spPr>
                <a:xfrm>
                  <a:off x="0" y="0"/>
                  <a:ext cx="{cx}" cy="{cy}"/>
                </a:xfrm>
                <a:prstGeom prst="rect"><a:avLst/></a:prstGeom>
              </pic:spPr>
            </pic:pic>
          </a:graphicData>
        </a:graphic>
      </wp:anchor>
    </w:drawing>
  </w:r>
</w:p>"""
    return etree.fromstring(xml)


def make_frame_paragraph_p(p: Paragraph, page_w_pt: float, page_h_pt: float, font_name: str):
    x_tw = _pt_to_twips(p.x0 * page_w_pt)
    y_tw = _pt_to_twips(p.y0 * page_h_pt)
    w_tw = max(1, _pt_to_twips((p.x1 - p.x0) * page_w_pt))
    h_tw = max(1, _pt_to_twips((p.y1 - p.y0) * page_h_pt))
    # Word stores font size in half-points.
    sz_halfpt = max(2, int(round(p.font_size_pt * 2)))
    bold_el = "<w:b/>" if p.bold else ""
    italic_el = "<w:i/>" if p.italic else ""
    font_escaped = html.escape(font_name, quote=True)
    color_hex = p.color_hex or "000000"
    rpr = (
        f'<w:rPr>'
        f'<w:rFonts w:ascii="{font_escaped}" w:hAnsi="{font_escaped}" w:cs="{font_escaped}"/>'
        f'<w:sz w:val="{sz_halfpt}"/><w:szCs w:val="{sz_halfpt}"/>'
        f'<w:color w:val="{color_hex}"/>{bold_el}{italic_el}'
        f'</w:rPr>'
    )
    # Preserve multi-line paragraph text: split on '\n' and insert <w:br/>
    # between runs so the Word frame stays visually two-line instead of
    # wrapping freely. The frontend editor already renders '\n' via
    # white-space: pre-wrap; this keeps the .docx consistent with it.
    segments = p.text.split("\n")
    runs_xml = ""
    for i, seg in enumerate(segments):
        seg_escaped = html.escape(seg, quote=False)
        if i > 0:
            runs_xml += f'<w:r>{rpr}<w:br/></w:r>'
        runs_xml += (
            f'<w:r>{rpr}<w:t xml:space="preserve">{seg_escaped}</w:t></w:r>'
        )
    xml = f"""<w:p {NS_DECL}>
  <w:pPr>
    <w:framePr w:w="{w_tw}" w:h="{h_tw}" w:hRule="atLeast"
               w:x="{x_tw}" w:y="{y_tw}"
               w:hAnchor="page" w:vAnchor="page" w:wrap="none"/>
    <w:spacing w:before="0" w:after="0" w:line="240" w:lineRule="auto"/>
    <w:ind w:left="0" w:right="0"/>
    <w:rPr>
      <w:rFonts w:ascii="{font_escaped}" w:hAnsi="{font_escaped}" w:cs="{font_escaped}"/>
      <w:sz w:val="{sz_halfpt}"/>
      <w:szCs w:val="{sz_halfpt}"/>
      <w:color w:val="{color_hex}"/>
    </w:rPr>
  </w:pPr>
  {runs_xml}
</w:p>"""
    return etree.fromstring(xml)


def _set_section_size_and_margins(section, page_w_pt: float, page_h_pt: float) -> None:
    section.page_width = Emu(_pt_to_emu(page_w_pt))
    section.page_height = Emu(_pt_to_emu(page_h_pt))
    section.left_margin = Emu(0)
    section.right_margin = Emu(0)
    section.top_margin = Emu(0)
    section.bottom_margin = Emu(0)
    section.header_distance = Emu(0)
    section.footer_distance = Emu(0)
    section.gutter = Emu(0)


def _make_section_break_p(page_w_pt: float, page_h_pt: float):
    """A paragraph whose only purpose is to carry a <w:sectPr> that ends the
    current section on a new page. Each PDF page gets its own section so
    page-anchored frames can't migrate across pages when the user edits."""
    w_tw = _pt_to_twips(page_w_pt)
    h_tw = _pt_to_twips(page_h_pt)
    xml = (
        f'<w:p {NS_DECL}>'
        f'<w:pPr>'
        f'<w:sectPr>'
        f'<w:pgSz w:w="{w_tw}" w:h="{h_tw}"/>'
        f'<w:pgMar w:top="0" w:right="0" w:bottom="0" w:left="0" '
        f'w:header="0" w:footer="0" w:gutter="0"/>'
        f'</w:sectPr>'
        f'</w:pPr>'
        f'</w:p>'
    )
    return etree.fromstring(xml)


def build_docx(pages: list[PageData], out_path: Path, font_name: str) -> None:
    """Build a multi-section docx — one section per PDF page. Section-per-page
    is what keeps `<w:framePr>` frames pinned to the page they were placed
    on. With a single section + manual page breaks, frames collapse onto
    page 1 the moment the user drags one in Word (Word re-anchors legacy
    frames when it recalculates flow)."""
    if not pages:
        raise ValueError("build_docx called with no pages")
    document = Document()
    # python-docx always starts with one section. Keep it; its <w:sectPr>
    # sits at the end of <w:body> and describes the *last* section.
    body_section = document.sections[0]
    _set_section_size_and_margins(
        body_section, pages[-1].width_pt, pages[-1].height_pt
    )

    main_part = document.part
    body = document.element.body
    sectPr_tail = body.find(qn("w:sectPr"))

    # Clear the default empty paragraph so the document starts clean.
    for child in list(body):
        if child.tag != qn("w:sectPr"):
            body.remove(child)

    pic_id_seq = 1000
    for i, page in enumerate(pages):
        rid, _image = main_part.get_or_add_image(str(page.bg_image_path))

        pic_id_seq += 1
        bg_p = make_background_picture_p(rid, pic_id_seq, page.width_pt, page.height_pt)
        body.insert(list(body).index(sectPr_tail), bg_p)

        for para in page.paragraphs:
            frame_p = make_frame_paragraph_p(para, page.width_pt, page.height_pt, font_name)
            body.insert(list(body).index(sectPr_tail), frame_p)

        # Every page needs a trailing flow-height paragraph so Word actually
        # paginates the section and our floating frames anchor correctly.
        # Pages 0..N-2 close their section with an inline <w:sectPr>.
        # The last page uses an empty paragraph — its section is closed by
        # the body-level <w:sectPr> that python-docx keeps at the end.
        if i < len(pages) - 1:
            br_p = _make_section_break_p(page.width_pt, page.height_pt)
        else:
            br_p = etree.fromstring(f'<w:p {NS_DECL}/>')
        body.insert(list(body).index(sectPr_tail), br_p)

    document.save(str(out_path))


# ---------------------------------------------------------------------------
# Per-PDF conversion
# ---------------------------------------------------------------------------


def extract_pages(
    client: documentai.DocumentProcessorServiceClient,
    resource_name: str,
    pdf_path: Path,
    bg_out_dir: Path,
    dpi: int,
    font_scale: float,
    bg_name_prefix: str | None = None,
    log=print,
) -> list[PageData]:
    """Run OCR + rasterize + erase + cluster. Returns PageData per page with
    bg images saved to bg_out_dir. Separated from build_docx so the backend
    can edit paragraph text between extract and build."""
    bg_out_dir.mkdir(parents=True, exist_ok=True)
    prefix = bg_name_prefix if bg_name_prefix is not None else pdf_path.stem

    log(f"  [1/3] Rasterizing PDF at {dpi} DPI (bg) + {OCR_DPI} DPI (OCR) ...")
    rasters = rasterize_pdf(pdf_path, dpi)
    ocr_rasters = rasterize_pdf(pdf_path, OCR_DPI) if OCR_DPI != dpi else rasters
    image_rects_per_page = extract_image_rects(pdf_path)
    # Vector cluster detection is disabled — on dense Adobe Sign audit pages
    # it fused divider lines + body strokes into page-sized rects that
    # swallowed real paragraph text. Signatures are protected downstream via
    # the Adobe-Sign-keyword rule instead.

    log(f"  [2/3] Document AI OCR ({len(rasters)} page image(s)) ...")
    page_docs: list[documentai.Document] = [
        process_image_ocr(client, resource_name, img) for img, _, _ in ocr_rasters
    ]

    log(f"  [3/3] Erasing text + clustering lines ({len(rasters)} pages) ...")
    pages_data: list[PageData] = []
    total_rotated_skipped = 0
    for page_index, (image, page_w_pt, page_h_pt) in enumerate(rasters):
        document = page_docs[page_index]
        page_obj = document.pages[0] if document.pages else None
        ocr_image = ocr_rasters[page_index][0]
        image_rects = (
            image_rects_per_page[page_index]
            if page_index < len(image_rects_per_page)
            else []
        )

        # DocAI owns layout (column-aware line grouping) + per-token style.
        # Vision supplies text content for lines whose glyphs DocAI couldn't
        # decode, and covers any region DocAI missed entirely (gap-fill).
        vision_words_all = vision_detect_words(ocr_image)
        # Drop Vision words whose center sits inside an embedded image
        # (logos, stamps) — we leave them in the background and keep their
        # internal text out of the editor.
        vision_words = [
            w for w in vision_words_all
            if not _bbox_center_in_rects(
                (w["x0"], w["y0"], w["x1"], w["y1"]), image_rects
            )
        ]

        if page_obj is None:
            log(f"    ! page {page_index + 1} DocAI returned no pages")
            lines: list[Line] = []
            skipped = 0
            docai_line_bboxes: list[tuple[float, float, float, float]] = []
            docai_erase = _docai_erase_bboxes(None)
        else:
            lines, skipped, docai_line_bboxes = extract_lines_for_page(
                document, 0, page_h_pt, font_scale, vision_words=vision_words
            )
            docai_erase = _docai_erase_bboxes(page_obj)

        # Signature keyword protection disabled — it caused too much
        # collateral damage (swallowing nearby lines, audit-page body
        # text). Signatures stay protected only via embedded image rects.
        signature_rects: list[tuple[float, float, float, float]] = []

        # Logo filter: strip DocAI lines/tokens whose center is inside an
        # embedded image rect. The image stays in the background untouched.
        if image_rects:
            lines = [
                ln for ln in lines
                if not _bbox_center_in_rects(
                    (ln.x0, ln.y0, ln.x1, ln.y1), image_rects
                )
            ]
            docai_line_bboxes = [
                b for b in docai_line_bboxes
                if not _bbox_center_in_rects(b, image_rects)
            ]
            docai_erase = [
                b for b in docai_erase
                if not _bbox_center_in_rects(b, image_rects)
            ]

        # Gap-fill: Vision words that landed in no DocAI line bbox. Group
        # them by y-row so a visual row becomes ONE Line (and therefore one
        # editable/translatable frame) instead of one Line per word.
        gap_words = _vision_words_outside_lines(vision_words, docai_line_bboxes)
        gap_rows = _group_words_by_y_rows(gap_words, page_h_pt)
        for row in gap_rows:
            if not row:
                continue
            row_sorted = sorted(row, key=lambda w: w["x0"])
            rx0 = min(w["x0"] for w in row_sorted)
            ry0 = min(w["y0"] for w in row_sorted)
            rx1 = max(w["x1"] for w in row_sorted)
            ry1 = max(w["y1"] for w in row_sorted)
            row_text = " ".join(w["text"] for w in row_sorted)
            h_pt = max(
                FONT_SIZE_MIN_PT,
                min(FONT_SIZE_MAX_PT, (ry1 - ry0) * page_h_pt * font_scale),
            )
            lines.append(
                Line(
                    text=row_text,
                    x0=rx0, y0=ry0, x1=rx1, y1=ry1,
                    font_size_pt=h_pt,
                    bold=False, italic=False, color_hex="000000",
                )
            )

        # Erase: union of all DocAI token bboxes + all Vision word bboxes.
        erase_list = list(docai_erase)
        for w in vision_words:
            erase_list.append((w["x0"], w["y0"], w["x1"], w["y1"]))
        erased = erase_bboxes(image, erase_list)
        bg_path = bg_out_dir / f"{prefix}_page{page_index + 1}_bg.png"
        erased.save(bg_path, format="PNG")

        skipped_logo_words = len(vision_words_all) - len(vision_words)
        log(
            f"    page {page_index + 1}: DocAI lines={len(docai_line_bboxes)}, "
            f"Vision words={len(vision_words)}, gap-fill={len(gap_words)}, "
            f"logo-skipped={skipped_logo_words} (images={len(image_rects)})"
        )
        total_rotated_skipped += skipped
        paragraphs = cluster_lines(lines, page_w_pt, page_h_pt)
        pages_data.append(
            PageData(
                width_pt=page_w_pt,
                height_pt=page_h_pt,
                bg_image_path=bg_path,
                paragraphs=paragraphs,
            )
        )
    if total_rotated_skipped:
        log(
            f"    ! skipped {total_rotated_skipped} rotated line(s); "
            "rotated text is not reconstructed."
        )
    return pages_data


def convert_pdf(
    client: documentai.DocumentProcessorServiceClient,
    resource_name: str,
    pdf_path: Path,
    out_dir: Path,
    dpi: int,
    font_name: str,
    font_scale: float,
) -> None:
    pages_data = extract_pages(
        client=client,
        resource_name=resource_name,
        pdf_path=pdf_path,
        bg_out_dir=out_dir,
        dpi=dpi,
        font_scale=font_scale,
    )
    print(f"  [4/4] Writing .docx ...")
    out_path = out_dir / f"{pdf_path.stem}.docx"
    build_docx(pages_data, out_path, font_name)
    print(f"  -> {out_path}")


# ---------------------------------------------------------------------------
# Discovery + CLI
# ---------------------------------------------------------------------------


def iter_pdf_inputs(input_path: Path) -> Iterable[Path]:
    if input_path.is_file():
        yield input_path
        return
    if input_path.is_dir():
        for p in sorted(input_path.iterdir()):
            if p.is_file() and p.suffix.lower() == ".pdf":
                yield p
        return
    raise FileNotFoundError(f"Input not found: {input_path}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Convert scanned PDFs to visually-identical editable .docx via "
            "Google Document AI Document OCR."
        )
    )
    parser.add_argument("--project-id", default=os.environ.get("DOCAI_PROJECT_ID"))
    parser.add_argument("--location", default=os.environ.get("DOCAI_LOCATION", "eu"))
    parser.add_argument("--processor-id", default=os.environ.get("DOCAI_PROCESSOR_ID"))
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--dpi", type=int, default=RENDER_DPI)
    parser.add_argument("--font", default=DEFAULT_FONT)
    parser.add_argument(
        "--font-scale",
        type=float,
        default=FONT_SIZE_FROM_BBOX,
        help=(
            "Multiplier applied to the tallest token bbox height (pt) per "
            "line to compute the rendered Word font size. 1.0 means the "
            "bbox height IS the font size. Increase if text looks too "
            "small in Word, decrease if too big."
        ),
    )
    args = parser.parse_args()
    missing = [
        flag
        for flag, value in (
            ("--project-id / DOCAI_PROJECT_ID", args.project_id),
            ("--processor-id / DOCAI_PROCESSOR_ID", args.processor_id),
        )
        if not value
    ]
    if missing:
        parser.error("missing required: " + ", ".join(missing))
    return args


def main() -> int:
    args = parse_args()
    if not os.environ.get("GOOGLE_APPLICATION_CREDENTIALS"):
        print(
            "Warning: GOOGLE_APPLICATION_CREDENTIALS is not set. "
            "Authentication will fail unless you are running in a GCP "
            "environment with default credentials.",
            file=sys.stderr,
        )
    input_path = Path(args.input)
    output_dir = Path(args.output)
    pdf_paths = list(iter_pdf_inputs(input_path))
    if not pdf_paths:
        print(f"No PDFs found at {input_path}", file=sys.stderr)
        return 1
    client = get_client(args.location)
    resource_name = (
        f"projects/{args.project_id}/locations/{args.location}"
        f"/processors/{args.processor_id}"
    )
    failures = 0
    for pdf_path in pdf_paths:
        print(f"Processing: {pdf_path.name}")
        try:
            convert_pdf(
                client=client,
                resource_name=resource_name,
                pdf_path=pdf_path,
                out_dir=output_dir,
                dpi=args.dpi,
                font_name=args.font,
                font_scale=args.font_scale,
            )
        except InvalidArgument as e:
            failures += 1
            size_kb = pdf_path.stat().st_size / 1024
            print(
                f"  ! InvalidArgument for {pdf_path.name} ({size_kb:.1f} KB)",
                file=sys.stderr,
            )
            print(f"    message: {e.message}", file=sys.stderr)
            print(f"    resource: {resource_name}", file=sys.stderr)
            print(
                "    hint: verify DOCAI_PROCESSOR_ID points at a Document OCR "
                "processor in the same region as DOCAI_LOCATION.",
                file=sys.stderr,
            )
        except Exception as e:
            failures += 1
            print(f"  ! Failed {pdf_path.name}: {type(e).__name__}: {e}", file=sys.stderr)
    if failures:
        print(f"Done with {failures} failure(s).", file=sys.stderr)
        return 1
    print("Done.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
