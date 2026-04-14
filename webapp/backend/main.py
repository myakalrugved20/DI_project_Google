"""FastAPI entry point.

Run from repo root so `scan_to_docx` is importable:
    uvicorn webapp.backend.main:app --reload
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

# Ensure both repo root (for `scan_to_docx`) and webapp dir (for `backend.*`)
# are importable regardless of the cwd uvicorn was launched from.
REPO_ROOT = Path(__file__).resolve().parents[2]
WEBAPP_DIR = Path(__file__).resolve().parents[1]
for _p in (REPO_ROOT, WEBAPP_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

# Hugging Face Spaces / Docker shim: `GOOGLE_APPLICATION_CREDENTIALS_JSON`
# carries the service-account JSON as a single env var. The google-cloud
# libraries expect `GOOGLE_APPLICATION_CREDENTIALS` to be a *file path*, so
# materialize the JSON to a temp file once at startup. Runs before any
# `google.cloud.*` imports so the libraries pick up the path.
_sa_json = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS_JSON")
if _sa_json and not os.environ.get("GOOGLE_APPLICATION_CREDENTIALS"):
    _sa_path = Path("/tmp/gcp-sa.json")
    _sa_path.write_text(_sa_json, encoding="utf-8")
    os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = str(_sa_path)

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from backend.config import PROJECTS_DIR
from backend.routers import download, project, translate, upload

app = FastAPI(title="Scanned PDF → Editable DOCX")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(upload.router, prefix="/api")
app.include_router(project.router, prefix="/api")
app.include_router(translate.router, prefix="/api")
app.include_router(download.router, prefix="/api")

app.mount(
    "/static/projects",
    StaticFiles(directory=str(PROJECTS_DIR)),
    name="projects",
)


@app.get("/api/health")
def health():
    return {"ok": True}


# Serve the built React frontend at the root when present (Docker image
# copies `webapp/frontend/dist` here). During local dev Vite serves the
# frontend from port 5173 so this mount is a no-op if the dir is missing.
_frontend_dist = REPO_ROOT / "webapp" / "frontend" / "dist"
if _frontend_dist.is_dir():
    app.mount(
        "/",
        StaticFiles(directory=str(_frontend_dist), html=True),
        name="frontend",
    )
