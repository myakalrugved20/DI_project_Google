# CLAUDE.md

Scanned/native PDF → visually-identical editable `.docx` converter, with an optional webapp wrapper that adds translation + in-browser editing.

## Architecture

```
PDF  ─►  PyMuPDF raster (200 DPI bg + 400 DPI OCR)
         ├─► Document AI (layout + style_info)   ─┐
         ├─► Vision document_text_detection      ─┤─►  merged Lines  ─►  cluster_lines ─►  Paragraphs
         │                                        │                                          │
         └─► image-rect / vector-cluster detect ─►│ (protect logos / signatures from OCR)    │
                                                                                             ▼
                                                                  erased PNG + <w:framePr> OOXML  ─►  .docx
```

### OCR role split (important)
- **DocAI owns layout**: `page.lines` is the authoritative visual-line structure; it handles multi-column forms correctly (each column is its own line stream).
- **Vision owns text content**: `document_text_detection` rescues glyphs DocAI can't decode (Type3 outlined fonts, broken ToUnicode maps). Vision's *line/paragraph* structure is NOT used — it fuses columns.
- **DocAI owns style**: `style_info` (bold/italic/size/color) per token is aggregated into each Line.
- **Vision is also the gap-fill**: words whose bbox sits in no DocAI line bbox are emitted as standalone Lines (after grouping into rows via `_group_words_by_y_rows`).
- Per DocAI line: if every token decoded, use DocAI text; else rebuild left-to-right from Vision words inside the line bbox. If DocAI produced one bbox covering multiple visual rows, `_group_words_by_y_rows` splits into sub-Lines.

## Key files

- `scan_to_docx.py` — the whole pipeline. Single file intentionally.
  - `process_image_ocr` — DocAI on a PNG (image-bytes, not PDF, so Google's renderer can't diverge from PyMuPDF's).
  - `vision_detect_words` — flat word list.
  - `extract_image_rects` — embedded raster image rects (logos).
  - `extract_lines_for_page` — returns `(lines, skipped_rotated, docai_line_bboxes)`.
  - `_group_words_by_y_rows` — groups by y-center, threshold `0.5 * min(h, rh)`.
  - `cluster_lines` — groups Lines into Paragraphs; left-edge must match within `LEFT_ALIGN_FACTOR * font_size` (~0.6×).
  - `extract_pages` — per-page orchestration.
  - `build_docx` — emits `<w:framePr>` frames + bg picture anchor.
- `webapp/backend/` — FastAPI wrappers (`routers/upload.py`, `services/extractor.py`, `services/docx_builder.py`, `services/project_manager.py`).
- `webapp/frontend/` — Vite + React editor. `src/components/TextBlock.tsx` renders each Paragraph; CSS `white-space: pre-wrap` handles embedded `\n`.

## Critical tunables (in `scan_to_docx.py`)

| Constant | Default | Purpose |
|---|---|---|
| `RENDER_DPI` | 200 | Background PNG DPI. |
| `OCR_DPI` | 400 | DPI of raster sent to OCR — higher helps outlined glyphs. |
| `FONT_SIZE_TOL` | 0.72 | Same-size ratio floor for clustering. |
| `LINE_GAP_FACTOR` | 1.4 | Vertical gap (× line height) allowed within a paragraph. |
| `LEFT_ALIGN_FACTOR` | 0.6 | Max `|Δx0|` in font-size units for cluster membership. Keep tight — loose values cause headings to absorb indented lines below. |
| Image-rect size caps | w≤40% / h≤15% / area≤10% of page | Anything larger isn't a logo; OCR still runs over it. |

## Newline handling in frames
`cluster_lines` joins lines with `\n`. `make_frame_paragraph_p` splits on `\n` and emits `<w:r><w:br/></w:r>` between runs so Word keeps visual line breaks. Frontend uses `white-space: pre-wrap` to render the same way.

## Known failure modes (from this session)

- **Adobe Sign flattened signatures**: cursive signature strokes aren't embedded images, so `extract_image_rects` doesn't catch them. Vector-cluster detection was attempted and reverted — it fused divider lines + body strokes into page-sized rects on audit-trail pages and swallowed body text. A keyword-based rule ("e-signed by" → protect strip above) was also attempted and reverted — protection zones from multiple stacked matches covered unrelated text. **Currently: signatures get OCR'd; fix is still open.**
- **Rotated text**: `_bbox_from_vertices` returns `None` when the quad isn't axis-aligned (tol 2%); those lines are skipped and counted.
- **Page-size mismatch across pages**: docx uses first page's dimensions for all pages.

## Running

Backend + frontend (Windows, bash):
```
/c/Python314/python.exe -m uvicorn webapp.backend.main:app --reload --port 8000
/c/Program\ Files/nodejs/npm.cmd run dev    # in webapp/frontend
```
Frontend at http://localhost:5173, backend at http://127.0.0.1:8000.

Env (via `.env` at repo root):
```
GOOGLE_APPLICATION_CREDENTIALS=<path to service-account JSON>
DOCAI_PROJECT_ID=...
DOCAI_LOCATION=us|eu
DOCAI_PROCESSOR_ID=<Document OCR processor id>
GCP_TRANSLATE_PROJECT_ID=...   # optional, defaults to DOCAI_PROJECT_ID
```
Service account needs: `roles/documentai.apiUser`, `roles/cloudtranslate.user`, `roles/cloudvision.user`.

CLI mode (no webapp):
```
python scan_to_docx.py --input file.pdf --output out
python scan_to_docx.py --input . --output out    # whole dir
```
