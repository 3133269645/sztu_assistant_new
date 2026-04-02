# =============================================================================
# skill/skill_standard.md 读写（仅该文件）
# =============================================================================

from __future__ import annotations

from pathlib import Path

from skill.function.paths import SKILL_ROOT, STANDARD_FILENAME


def _standard_path() -> Path:
    return SKILL_ROOT / STANDARD_FILENAME


def read_skill_standard() -> str:
    p = _standard_path()
    if not p.is_file():
        return ""
    try:
        return p.read_text(encoding="utf-8")
    except OSError:
        return ""


def write_skill_standard(content: str) -> dict:
    """覆盖写入规范全文。"""
    p = _standard_path()
    try:
        p.write_text(content or "", encoding="utf-8")
        return {"success": True, "path": str(p)}
    except OSError as e:
        return {"success": False, "error": str(e)}
