# -*- coding: utf-8 -*-
"""Runtime configuration/state utilities for desktop automation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

SKILL_DIR = Path(__file__).resolve().parents[1]
DEFAULT_ARTIFACTS_DIR = SKILL_DIR / "artifacts"
_CONFIG_CACHE: dict[str, Any] | None = None
_ABORT_FLAG = False


DEFAULT_CONFIG: dict[str, Any] = {
    "allowed_commands": ["notepad.exe", "mspaint.exe", "calc.exe", "write.exe", "explorer.exe"],
    "allow_right_click": True,
    "allow_hotkeys": True,
    "blocked_hotkeys": ["alt+f4", "win+d", "win+l", "ctrl+alt+delete"],
    "require_window_for_hotkeys": False,
    "artifacts_dir": "artifacts/desktop_automation",
    "default_confidence": 0.9,
    "default_timeout_ms": 10000,
    "default_move_duration_ms": 200,
    "default_type_interval_ms": 20,
    "failsafe_enabled": True,
    "max_workflow_steps": 50,
    "min_action_interval_ms": 50,
}


def _load_config_file() -> dict[str, Any]:
    config_path = SKILL_DIR / "config.jsonl"
    merged: dict[str, Any] = {}
    if not config_path.exists():
        return merged
    for line in config_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        obj = json.loads(line)
        if not isinstance(obj, dict):
            raise ValueError("Each config.jsonl line must be a JSON object.")
        merged.update(obj)
    return merged


def get_config() -> dict[str, Any]:
    global _CONFIG_CACHE
    if _CONFIG_CACHE is None:
        merged = dict(DEFAULT_CONFIG)
        merged.update(_load_config_file())
        _CONFIG_CACHE = merged
    return dict(_CONFIG_CACHE)


def resolve_artifacts_dir() -> Path:
    config = get_config()
    configured = str(config.get("artifacts_dir") or "artifacts/desktop_automation")
    path = SKILL_DIR / configured
    path.mkdir(parents=True, exist_ok=True)
    return path


def set_abort_flag(value: bool) -> None:
    global _ABORT_FLAG
    _ABORT_FLAG = bool(value)


def get_abort_flag() -> bool:
    return _ABORT_FLAG
