# Web app — Scanned PDF → Editable DOCX

A full-stack wrapper around `scan_to_docx.py`:

- **Upload** a scanned PDF + pick source language (with **Auto-detect**) and target language.
- Backend runs **Document AI OCR**, rasterizes + erases the page with PyMuPDF/Pillow, and **translates** paragraph text via **Google Cloud Translation v3**.
- **Two-pane editor**: left = original PDF preview (`react-pdf`); right = WYSIWYG canvas with the erased page background and draggable/resizable/contentEditable text blocks positioned from OCR bounding boxes.
- **Download** regenerates the `.docx` with your edits layered over the erased background.

## One-time GCP setup

1. Follow `README_SETUP.md` for Document AI (creds in `.env` at repo root).
2. Enable the Translate API:
   ```
   gcloud services enable translate.googleapis.com --project=YOUR_PROJECT_ID
   ```
3. Grant the same service account `roles/cloudtranslate.user`.
4. (Optional) set `GCP_TRANSLATE_PROJECT_ID` in `.env` if different from `DOCAI_PROJECT_ID`.

## Run

**Terminal 1 — backend** (from repo root so `scan_to_docx` is importable):
```
pip install -r requirements.txt
uvicorn webapp.backend.main:app --reload --port 8000
```

**Terminal 2 — frontend**:
```
cd webapp/frontend
npm install
npm run dev
```

Open http://localhost:5173.

## API

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/upload` | multipart `file` + `source_lang` (`auto`/`en`/…) + `target_lang` → returns project JSON |
| GET  | `/api/project/{id}` | full project JSON |
| POST | `/api/save-layout` | `{project_id, pages}` — persist edits |
| POST | `/api/translate` | `{project_id, source_lang, target_lang}` — re-translate |
| GET  | `/api/download/{id}` | rebuilt `.docx` |
| GET  | `/static/projects/{id}/source.pdf` | original PDF |
| GET  | `/static/projects/{id}/assets/page_N_bg.png` | text-erased page backgrounds |

## Editor UX

- **Click** a block → select → properties panel opens (size, color, bold, italic).
- **Drag** to move; **double-click** to edit text; **SE handle** to resize.
- **Undo / Redo** in the toolbar. **Re-translate** with a different target language without re-OCR.
- **Download** saves the current layout then downloads the `.docx`.

## Limits (inherited from `scan_to_docx.py`)

- Fonts substitute to Times New Roman (size/bold/italic/color preserved).
- Rotated / vertical text is skipped.
- Translated text may overflow narrow frames — resize blocks in the editor if needed.
