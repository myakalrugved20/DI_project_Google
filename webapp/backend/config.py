"""Backend configuration. Loads .env from repo root and exposes paths + env."""
from __future__ import annotations

import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
WEBAPP_DIR = BACKEND_DIR.parent
REPO_ROOT = WEBAPP_DIR.parent

# Load .env next to scan_to_docx.py so we share creds with the CLI.
from scan_to_docx import load_dotenv  # noqa: E402

load_dotenv(REPO_ROOT / ".env")

PROJECTS_DIR = BACKEND_DIR / "projects"
PROJECTS_DIR.mkdir(parents=True, exist_ok=True)

DOCAI_PROJECT_ID = os.environ.get("DOCAI_PROJECT_ID")
DOCAI_LOCATION = os.environ.get("DOCAI_LOCATION", "eu")
DOCAI_PROCESSOR_ID = os.environ.get("DOCAI_PROCESSOR_ID")
GCP_TRANSLATE_PROJECT_ID = os.environ.get("GCP_TRANSLATE_PROJECT_ID", DOCAI_PROJECT_ID)
GOOGLE_APPLICATION_CREDENTIALS = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")

DEFAULT_DPI = int(os.environ.get("WEBAPP_DPI", "200"))
DEFAULT_FONT = os.environ.get("WEBAPP_FONT", "Times New Roman")
DEFAULT_FONT_SCALE = float(os.environ.get("WEBAPP_FONT_SCALE", "1.0"))


def docai_resource_name() -> str:
    if not (DOCAI_PROJECT_ID and DOCAI_PROCESSOR_ID):
        raise RuntimeError(
            "Missing DOCAI_PROJECT_ID / DOCAI_PROCESSOR_ID — populate .env in repo root."
        )
    return (
        f"projects/{DOCAI_PROJECT_ID}/locations/{DOCAI_LOCATION}"
        f"/processors/{DOCAI_PROCESSOR_ID}"
    )
