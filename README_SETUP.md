# Scanned PDF → Visually-Identical Editable Word

`scan_to_docx.py` takes a scanned PDF and produces a `.docx` that **looks
like the original page** and whose text is still editable. Per-token
coordinates and font metadata come from **Google Document AI Document OCR**;
the page is rasterized with **PyMuPDF**, original text is erased from that
image with **Pillow**, and the final `.docx` layers editable text frames
over the erased page image.

## How it works (one paragraph)

For each PDF page, the script asks Document AI Document OCR for tokens,
lines, bounding boxes, and font style (size, bold, italic, color). It
rasterizes the page with PyMuPDF at 200 DPI and paints over every token's
bounding box with the sampled surrounding background color — that is the
"erased" page image. Then it clusters OCR lines into paragraphs based on
font-size similarity and line-spacing continuity, and writes the `.docx`
with the erased image as a full-page picture anchored behind the text, plus
one absolutely-positioned Word text frame (`<w:framePr>`) per paragraph on
top of it.

## 1. Google Cloud setup

### 1.1 Create / select a project, enable billing

1. <https://console.cloud.google.com/> → project picker → **New Project**.
2. Note the **Project ID** (the string, not the numeric number).
3. Link a billing account to the project. Document AI is a paid API with a
   free monthly tier.

### 1.2 Enable the Document AI API

Console: **APIs & Services → Library → "Document AI API" → Enable**.

Or `gcloud services enable documentai.googleapis.com --project=YOUR_PROJECT_ID`.

### 1.3 Create a service account + JSON key

1. **IAM & Admin → Service Accounts → Create service account.**
2. Grant role **Document AI API User** (`roles/documentai.apiUser`).
3. **Keys → Add Key → JSON** → download.
4. Save the JSON **outside** this project folder, e.g.
   `C:\Users\myaka\.gcp\docai-key.json`.

### 1.4 Create a Document OCR processor

> This script uses **Document OCR**, not Layout Parser. If you previously
> created a Layout Parser processor for the earlier version of this script,
> you can delete it — it's unused now.

1. Console → **Document AI → Processors → Create Processor**.
2. Category **General** → **Document OCR**.
3. Region: `us` or `eu` (pick the one where your data should live).
4. Copy the **Processor ID** from the processor page.

Document OCR's **`compute_style_info`** premium feature is what gives us
per-token font size / bold / italic / color. The script enables it
automatically via `ProcessOptions`. It adds a small per-page surcharge —
see Document AI pricing for current figures.

## 2. `.env`

Copy the template and fill it in:

```
copy .env.example .env
notepad .env
```

`.env` contents:

```
GOOGLE_APPLICATION_CREDENTIALS=C:\Users\myaka\.gcp\docai-key.json
DOCAI_PROJECT_ID=your-project-id
DOCAI_LOCATION=us
DOCAI_PROCESSOR_ID=your-document-ocr-processor-id
```

The script loads `.env` from its own folder at startup. CLI flags override
`.env`; real OS env vars override `.env` too.

## 3. Install Python deps

```
pip install -r requirements.txt
```

`requirements.txt`:

```
google-cloud-documentai>=2.29.0
python-docx>=1.1.2
pymupdf>=1.24.0
Pillow>=10.3.0
```

PyMuPDF ships as a self-contained wheel on Windows — no Poppler or
system-wide installs needed.

## 4. Run

### Single file

```
python scan_to_docx.py --input "06 Firmaattest NordicMojo AS 1.pdf" --output out
```

### Whole folder

```
python scan_to_docx.py --input . --output out
```

### Flags

| Flag | Default | Purpose |
| --- | --- | --- |
| `--input` | **required** | PDF file or directory of PDFs (non-recursive). |
| `--output` | **required** | Output directory (created if missing). |
| `--dpi` | `200` | Rasterization DPI for the background image. Higher = sharper image, larger .docx. |
| `--font` | `Times New Roman` | Default font family for text frames. |
| `--project-id` | from `.env` | Overrides `DOCAI_PROJECT_ID`. |
| `--location` | from `.env` | Overrides `DOCAI_LOCATION`. |
| `--processor-id` | from `.env` | Overrides `DOCAI_PROCESSOR_ID` (must be a Document OCR processor). |

### Output layout

```
out/
  06 Firmaattest NordicMojo AS 1.docx
  06 Firmaattest NordicMojo AS 1_page1_bg.png   # erased page, for debugging
  06 Firmaattest NordicMojo AS 1_page2_bg.png
  ...
```

Keeping the `_pageN_bg.png` files on disk is deliberate — if the .docx
looks wrong (doubled text, leftover glyphs, wrong colors), open the PNG
directly to see whether the erase step was the problem.

## 5. Verification checklist

1. **Dependency smoke test**
   ```
   python -c "import fitz, PIL, docx; from google.cloud import documentai; print('ok')"
   ```
2. **Convert one small PDF:**
   ```
   python scan_to_docx.py --input "06 Firmaattest NordicMojo AS 1.pdf" --output out
   ```
   Expect 4 "[N/4]" progress lines and a final "-> out\...\.docx" line.
3. **Open the .docx in Word alongside the original PDF** and compare:
   - Page size matches (Word: Layout → Size).
   - Body paragraphs, headings, and footer lines sit in visually the same
     spots as in the PDF (a few mm tolerance is normal).
   - No "doubled" text (image text visible behind Word text). If you see
     doubling, open `..._page1_bg.png` and check whether text was erased.
4. **Edit test:** click into a paragraph frame, change a word, save. Word
   should accept the edit and the background image shouldn't change.
5. **Batch run:** `--input .` over the 4 bundled PDFs should produce 4
   `.docx` files in `out/`.

## 6. Known limits

- **Exact fonts are not reproduced.** Word uses Times New Roman (or whatever
  `--font` you pass) as a substitute. Font **size**, **bold**, **italic**
  and **color** do come from OCR.
- **Large text edits may overflow a frame.** Small word-level edits are
  safe; adding whole sentences to a small frame can push text outside the
  frame's box.
- **Rotated / vertical text is skipped.** The script logs the count per
  PDF; those glyphs will appear as erased blank space on the background
  image with no editable text overlay.
- **Page-size mismatch across pages.** The document uses the first page's
  dimensions; pages with different sizes will be distorted. (None of the
  bundled PDFs have this problem.)
- **Sync API size limit.** `process_document` (inline) has ~20 MB / ~15
  page limits. Larger files raise `InvalidArgument` — switch to batch
  processing via GCS (not implemented; none of the bundled PDFs need it).
