# -*- coding: utf-8 -*-
"""Logging helpers for desktop automation artifacts."""

from __future__ import annotations

import json
import traceback
from pathlib import Path
from typing import Any

from .models import now_timestamp
from .runtime_state import resolve_artifacts_dir


def ensure_run_dir(prefix: str = "run") -> Path:
    run_dir = resolve_artifacts_dir() / f"{prefix}_{now_timestamp()}"
    run_dir.mkdir(parents=True, exist_ok=True)
    return run_dir


def write_json(path: Path, data: dict[str, Any]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(path)


def append_jsonl(path: Path, record: dict[str, Any]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    return str(path)


def make_resolution_log(target_name: str, candidates: list[dict[str, Any]], matched_target: dict[str, Any] | None, strategy_used: list[str], failure_reason: str | None = None, verification: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "target_name": target_name,
        "normalized_target": str(target_name or "").strip().lower(),
        "candidates": candidates,
        "matched_target": matched_target,
        "strategy_used": strategy_used,
        "failure_reason": failure_reason,
        "verification": verification,
    }


def exception_summary(exc: BaseException) -> dict[str, Any]:
    return {
        "error_type": exc.__class__.__name__,
        "message": str(exc),
        "traceback": traceback.format_exc(limit=10),
    }
