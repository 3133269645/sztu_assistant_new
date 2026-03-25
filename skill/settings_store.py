# =============================================================================
# Web 端 Skill 开关与用户参数（合并进各 Skill 的 config 读取逻辑）
# 存储：web/data/skill_settings.json
# =============================================================================

from __future__ import annotations

import json
import os
from typing import Any, Dict

_SKILLS_KEY = "skills"


def _settings_path() -> str:
    base = os.path.dirname(os.path.abspath(__file__))
    return os.path.normpath(os.path.join(base, "..", "web", "data", "skill_settings.json"))


def load_skill_settings() -> Dict[str, Any]:
    path = _settings_path()
    if not os.path.isfile(path):
        return {_SKILLS_KEY: {}}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return {_SKILLS_KEY: {}}
        if not isinstance(data.get(_SKILLS_KEY), dict):
            data[_SKILLS_KEY] = {}
        return data
    except Exception:
        return {_SKILLS_KEY: {}}


def save_skill_settings(data: Dict[str, Any]) -> None:
    path = _settings_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if _SKILLS_KEY not in data or not isinstance(data[_SKILLS_KEY], dict):
        data = {**data, _SKILLS_KEY: data.get(_SKILLS_KEY) or {}}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def get_skill_user_config(skill_id: str) -> Dict[str, Any]:
    st = load_skill_settings().get(_SKILLS_KEY, {}).get(skill_id, {})
    uc = st.get("user_config")
    return dict(uc) if isinstance(uc, dict) else {}


def update_skill_entry(skill_id: str, enabled: bool, user_config: Dict[str, Any]) -> None:
    data = load_skill_settings()
    skills = data.setdefault(_SKILLS_KEY, {})
    skills[skill_id] = {"enabled": bool(enabled), "user_config": dict(user_config or {})}
    save_skill_settings(data)
