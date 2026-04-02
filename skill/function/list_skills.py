# =============================================================================
# 列出 skill/ 下已存在的业务 Skill 目录（排除 function、run_skill_constructor 等元目录）
# =============================================================================

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

from skill.function.paths import SKILL_ROOT

_SKIP_NAMES = {"function", "run_skill_constructor", "__pycache__"}


def list_existing_skills() -> Dict[str, Any]:
    names: List[str] = []
    for d in sorted(SKILL_ROOT.iterdir(), key=lambda p: p.name):
        if not d.is_dir() or d.name.startswith("_"):
            continue
        if d.name in _SKIP_NAMES:
            continue
        um = d / "use_manual.py"
        tp = d / "tool.py"
        if um.is_file() and tp.is_file():
            names.append(d.name)
    return {"success": True, "skills": names, "count": len(names)}
