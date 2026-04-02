# =============================================================================
# 流水线结束后：解析产物中的 skill/<子目录>，写入 skill_settings.json（启用）
# =============================================================================

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Optional

from General_functions.utils import get_project_root
from skill.function.constants import (
    ACCEPTANCE_MD,
    CODE_AUDIT_REPORT_MD,
    DEV_COMPLETION_MD,
    FINAL_SKILL_REPORT_MD,
    REQUIREMENT_MD,
    SKILL_PLAN_MD,
    TUNING_MD,
)
from skill.registry import discover
from skill.settings_store import update_skill_entry

logger = logging.getLogger(__name__)

# 产物中若误匹配到这些名，忽略
_SKIP_SUBDIR = frozenset({"function", "run_skill_constructor", "__pycache__"})

_SKILL_PATH = re.compile(r"skill[/\\]([^/\\\s\r\n]+)")

_ORDERED_MD = (
    SKILL_PLAN_MD,
    DEV_COMPLETION_MD,
    FINAL_SKILL_REPORT_MD,
    REQUIREMENT_MD,
    ACCEPTANCE_MD,
    CODE_AUDIT_REPORT_MD,
    TUNING_MD,
)


def _run_dir_text(run_dir: Path) -> str:
    chunks: list[str] = []
    seen: set[str] = set()
    for name in _ORDERED_MD:
        p = run_dir / name
        if p.is_file():
            seen.add(name)
            chunks.append(p.read_text(encoding="utf-8", errors="replace"))
    try:
        for p in sorted(run_dir.glob("*.md")):
            if p.name not in seen:
                chunks.append(p.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        pass
    return "\n".join(chunks)


def skill_dir_from_run(run_dir: Path) -> Optional[Path]:
    """从 run 目录 Markdown 中解析第一个存在的 skill/<子目录>。"""
    root = (Path(get_project_root()).resolve() / "skill")
    if not root.is_dir():
        return None
    blob = _run_dir_text(run_dir)
    for m in _SKILL_PATH.finditer(blob):
        sub = m.group(1).strip("/\\")
        if not sub or sub in _SKIP_SUBDIR:
            continue
        cand = (root / sub).resolve()
        try:
            cand.relative_to(root)
        except ValueError:
            continue
        if cand.is_dir():
            return cand
    return None


def register_built_skill_enabled(run_dir: Path) -> Optional[str]:
    target = skill_dir_from_run(run_dir)
    if target is None:
        logger.warning("built_skill_register：无法解析 Skill 目录：%s", run_dir)
        return None

    want = target.resolve()
    _, skills_map, _ = discover()
    for sid, cfg in skills_map.items():
        fp = (cfg.get("folder_path") or "").strip()
        if not fp:
            continue
        try:
            if Path(fp).resolve() == want:
                update_skill_entry(sid, True, {})
                logger.info("built_skill_register：已启用「%s」→ %s", sid, want)
                return sid
        except OSError:
            continue

    logger.warning("built_skill_register：discover 中无此目录（检查 TOOLS/FUNCTION_REGISTRY）：%s", want)
    return None


# 兼容旧代码（如 runner 中清理 tests/）
guess_skill_package_dir = skill_dir_from_run
