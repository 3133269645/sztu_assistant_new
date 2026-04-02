# -*- coding: utf-8 -*-
"""Shared helpers for browser_automation."""

from __future__ import annotations

import os
import random
import time
from pathlib import Path
from typing import Any, Dict, Optional

from .config_loader import cfg_get

_BASE_DIR = Path(__file__).resolve().parent.parent


def now_ms() -> int:
    return int(time.time() * 1000)


def ensure_artifacts_dir() -> str:
    configured = str(cfg_get("artifacts_dir", "artifacts") or "artifacts")
    path = Path(configured)
    if not path.is_absolute():
        path = _BASE_DIR / configured
    path.mkdir(parents=True, exist_ok=True)
    return str(path)


def maybe_jitter() -> None:
    if not bool(cfg_get("random_delay.enabled", False)):
        return
    min_ms = int(cfg_get("random_delay.min_ms", 120))
    max_ms = int(cfg_get("random_delay.max_ms", 420))
    if min_ms < 0 or max_ms < min_ms:
        return
    time.sleep(random.randint(min_ms, max_ms) / 1000.0)


def sleep_random(min_ms: int = 120, max_ms: int = 420) -> Dict[str, Any]:
    if min_ms < 0 or max_ms < 0 or max_ms < min_ms:
        raise ValueError("invalid min_ms/max_ms")
    duration = random.randint(int(min_ms), int(max_ms))
    time.sleep(duration / 1000.0)
    return {"slept_ms": duration}


def step_log(name: str, *, ok: bool, started_ms: int, extra: Optional[Dict[str, Any]] = None, err: Optional[str] = None) -> Dict[str, Any]:
    payload: Dict[str, Any] = {"step": name, "ok": bool(ok), "elapsed_ms": now_ms() - started_ms}
    if extra:
        payload.update(extra)
    if err:
        payload["error"] = err
    return payload
