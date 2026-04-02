# -*- coding: utf-8 -*-
"""Load merged config for the browser_automation Skill."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

SKILL_ID = "browser_automation"
_BASE_DIR = Path(__file__).resolve().parent.parent
_CONFIG_PATH = _BASE_DIR / "config.jsonl"


def load_default_config() -> Dict[str, Any]:
    config: Dict[str, Any] = {}
    if not _CONFIG_PATH.exists():
        return config
    try:
        with _CONFIG_PATH.open("r", encoding="utf-8") as file:
            for line in file:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except Exception:
                    continue
                if isinstance(row, dict):
                    config.update(row)
    except Exception:
        return config
    return config


def load_effective_config() -> Dict[str, Any]:
    base = load_default_config()
    try:
        from skill.settings_store import get_skill_user_config

        user = get_skill_user_config(SKILL_ID)
        if not user:
            user = get_skill_user_config("浏览器自动化")  # legacy skill_id
    except Exception:
        user = None
    if not isinstance(user, dict):
        return base
    merged = dict(base)
    for key, value in user.items():
        if value is None:
            continue
        if isinstance(value, str) and not value.strip():
            continue
        merged[key] = value
    return merged


def get_config() -> Dict[str, Any]:
    return load_effective_config()


def cfg_get(path: str, default: Any = None) -> Any:
    current: Any = load_effective_config()
    for part in path.split("."):
        if not isinstance(current, dict) or part not in current:
            return default
        current = current[part]
    return current
