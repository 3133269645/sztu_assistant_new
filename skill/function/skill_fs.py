# =============================================================================
# 相对 skill/ 的路径读写（commonpath 防逃逸）
# =============================================================================

from __future__ import annotations

from pathlib import Path
from typing import Dict, Union

from skill.function.paths import SKILL_ROOT


def _resolve_under_skill(relative_path: str) -> Path:
    rel = (relative_path or "").strip().replace("\\", "/").lstrip("/")
    if not rel or ".." in Path(rel).parts:
        raise ValueError("非法路径")
    p = (SKILL_ROOT / rel).resolve()
    skill_resolved = SKILL_ROOT.resolve()
    try:
        p.relative_to(skill_resolved)
    except ValueError as e:
        raise ValueError("路径必须位于 skill/ 目录下") from e
    return p


def read_file(relative_path: str) -> Dict[str, Union[bool, str]]:
    try:
        p = _resolve_under_skill(relative_path)
        if not p.is_file():
            return {"success": False, "error": f"不是文件或不存在: {relative_path}"}
        text = p.read_text(encoding="utf-8", errors="replace")
        return {"success": True, "path": str(p), "content": text}
    except ValueError as e:
        return {"success": False, "error": str(e)}
    except OSError as e:
        return {"success": False, "error": str(e)}


def write_file(relative_path: str, content: str) -> Dict[str, Union[bool, str]]:
    try:
        p = _resolve_under_skill(relative_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content or "", encoding="utf-8")
        return {"success": True, "path": str(p)}
    except ValueError as e:
        return {"success": False, "error": str(e)}
    except OSError as e:
        return {"success": False, "error": str(e)}
