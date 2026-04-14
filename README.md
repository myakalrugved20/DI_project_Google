---
title: Google DI Project
emoji: 📄
colorFrom: blue
colorTo: green
sdk: docker
app_port: 7860
pinned: false
---

# Scanned PDF → Editable DOCX

See `README_SETUP.md` for CLI usage and `webapp/README.md` for the webapp.

## Running on this Space

The Docker image builds the React frontend into `webapp/frontend/dist/` and runs the FastAPI backend on port 7860. To make the app work, set these **Space secrets** (Settings → Variables and secrets):

| Secret | Value |
|---|---|
| `DOCAI_PROJECT_ID` | your GCP project id |
| `DOCAI_LOCATION` | `us` or `eu` |
| `DOCAI_PROCESSOR_ID` | Document OCR processor id |
| `GOOGLE_APPLICATION_CREDENTIALS_JSON` | full contents of the service-account JSON (paste as one value) |

The backend code expects `GOOGLE_APPLICATION_CREDENTIALS` to be a **file path**, so you'll need a tiny startup shim to write the JSON secret to a file and point the env var at it. Two options:

1. Modify `webapp/backend/main.py` on startup to read `GOOGLE_APPLICATION_CREDENTIALS_JSON`, write it to `/tmp/sa.json`, and set `GOOGLE_APPLICATION_CREDENTIALS=/tmp/sa.json`.
2. Use Space secrets of type file (if available on your plan) and point `GOOGLE_APPLICATION_CREDENTIALS` at the mounted path.

## Known deployment limits

- The backend stores project state under `webapp/backend/projects/` on local disk. Spaces lose this on restart. For persistence, move to GCS or use HF Space persistent storage.
- Document AI + Vision + rasterization on a multi-page PDF can take 30s+. Make sure the Space has enough CPU/memory (at least "CPU upgrade").
