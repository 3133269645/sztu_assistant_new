from __future__ import annotations

import os
import re
import uuid
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]


def make_run_id() -> str:
    return uuid.uuid4().hex[:12]


def safe_filename(filename: str | None, default_stem: str = "generated_pdf") -> str:
    raw = (filename or "").strip()
    if not raw:
        raw = default_stem
    raw = raw.replace('\\', '_').replace('/', '_')
    raw = re.sub(r"[^A-Za-z0-9._-]+", "_", raw).strip("._") or default_stem
    if not raw.lower().endswith('.pdf'):
        raw = f"{raw}.pdf"
    return raw


def safe_subdir(subdir: str | None, default: str = "outputs") -> str:
    raw = (subdir or default).strip().replace('\\', '/')
    parts = [p for p in raw.split('/') if p not in ('', '.', '..')]
    return '/'.join(parts) if parts else default


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def is_within(base: Path, target: Path) -> bool:
    try:
        target.resolve().relative_to(base.resolve())
        return True
    except Exception:
        return False


def normalize_existing_image_path(path_str: str) -> Path:
    candidate = Path(path_str).expanduser()
    if not candidate.is_absolute():
        candidate = (Path.cwd() / candidate).resolve()
    else:
        candidate = candidate.resolve()
    if not candidate.exists():
        raise FileNotFoundError(f"Image file not found: {path_str}")
    if not candidate.is_file():
        raise FileNotFoundError(f"Image path is not a file: {path_str}")
    return candidate
