"""Google Cloud Translation v3 wrapper with auto-detect support."""
from __future__ import annotations

import os
import re
import time
from typing import List, Optional

from google.cloud import translate_v3 as translate
from google.oauth2 import service_account

from backend.config import GCP_TRANSLATE_PROJECT_ID, GOOGLE_APPLICATION_CREDENTIALS
from backend.models.schemas import ProjectModel

_client = None
_project_id = None

_BATCH_SIZE = 512
_BATCH_CODEPOINTS = 25_000


def _get_client():
    global _client, _project_id
    if _client is not None:
        return _client, _project_id
    creds_path = GOOGLE_APPLICATION_CREDENTIALS
    if creds_path and os.path.isfile(creds_path):
        credentials = service_account.Credentials.from_service_account_file(creds_path)
        _project_id = GCP_TRANSLATE_PROJECT_ID or credentials.project_id
        _client = translate.TranslationServiceClient(credentials=credentials)
        print(f"[translator] using service-account creds; project={_project_id}", flush=True)
    else:
        _project_id = GCP_TRANSLATE_PROJECT_ID
        _client = translate.TranslationServiceClient()
        print(f"[translator] using ADC; project={_project_id}", flush=True)
    if not _project_id:
        raise RuntimeError("GCP_TRANSLATE_PROJECT_ID / DOCAI_PROJECT_ID must be set.")
    return _client, _project_id


def _skip(text: str) -> bool:
    if not text or not text.strip():
        return True
    # Skip numeric / punctuation-only strings.
    if re.match(r"^[\d\s\W]+$", text) and not re.search(r"[A-Za-z]", text):
        return True
    return False


def _batches(items):
    batch, cp = [], 0
    for pair in items:
        t_cp = len(pair[1])
        if batch and (len(batch) >= _BATCH_SIZE or cp + t_cp > _BATCH_CODEPOINTS):
            yield batch
            batch, cp = [], 0
        batch.append(pair)
        cp += t_cp
    if batch:
        yield batch


class TranslationError(RuntimeError):
    pass


def translate_texts(texts: List[str], src: str = "auto", dest: str = "en") -> List[str]:
    client, project_id = _get_client()
    parent = f"projects/{project_id}/locations/global"
    results: List[Optional[str]] = [None] * len(texts)
    to_send = []
    for i, t in enumerate(texts):
        if _skip(t):
            results[i] = t
        else:
            to_send.append((i, t))
    source = None if (src or "auto") == "auto" else src
    first_err: Optional[Exception] = None
    for batch in _batches(to_send):
        idxs = [i for i, _ in batch]
        payload = [t for _, t in batch]
        last_err: Optional[Exception] = None
        for attempt in range(3):
            try:
                req = {
                    "parent": parent,
                    "contents": payload,
                    "target_language_code": dest,
                    "mime_type": "text/plain",
                }
                if source:
                    req["source_language_code"] = source
                resp = client.translate_text(request=req)
                for j, tr in enumerate(resp.translations):
                    results[idxs[j]] = tr.translated_text
                last_err = None
                break
            except Exception as e:
                last_err = e
                print(f"[translator] attempt {attempt + 1} failed: {type(e).__name__}: {e}", flush=True)
                time.sleep(1.5 * (attempt + 1))
        if last_err is not None:
            first_err = first_err or last_err
            print(f"[translator] batch FAILED permanently; keeping originals. parent={parent}", flush=True)
            for j, idx in enumerate(idxs):
                if results[idx] is None:
                    results[idx] = payload[j]
    if first_err is not None and to_send:
        raise TranslationError(str(first_err))
    return [r if r is not None else "" for r in results]


_MIN_FONT_PT = 5.0


def _fit_font(original_text: str, new_text: str, original_pt: float) -> float:
    """Shrink font proportionally to length ratio so translated text fits the
    original bbox. No-op when translation is shorter. Clamped to _MIN_FONT_PT."""
    if not original_text or not new_text:
        return original_pt
    ratio = len(original_text) / len(new_text)
    if ratio >= 1.0:
        return original_pt
    # Square-rooted ratio — length grows roughly linearly but wrapping also
    # gives us vertical room, so we don't need to divide font area fully by
    # length. sqrt keeps shrink gentle.
    import math
    return max(_MIN_FONT_PT, original_pt * math.sqrt(ratio))


def translate_project(project: ProjectModel, src: str, dest: str) -> ProjectModel:
    """Translate every paragraph's text field in-place and return project."""
    flat: List[str] = []
    locs: list[tuple[int, int]] = []
    for pi, page in enumerate(project.pages):
        for bi, para in enumerate(page.paragraphs):
            flat.append(para.text)
            locs.append((pi, bi))
    if not flat:
        return project
    translated = translate_texts(flat, src=src, dest=dest)
    for (pi, bi), new_text in zip(locs, translated):
        para = project.pages[pi].paragraphs[bi]
        para.font_size_pt = _fit_font(para.text, new_text, para.font_size_pt)
        para.text = new_text
    project.source_lang = src
    project.target_lang = dest
    return project
