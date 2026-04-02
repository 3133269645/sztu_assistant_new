# =============================================================================
# Skill 构建团队：执行流水线并返回路径与摘要
# =============================================================================

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from General_functions.utils import get_project_root


def submit_skill_build_to_product(
    task: str,
    requirement_paths: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    task：需求说明（自然语言）。
    requirement_paths：可选，相对项目根的路径列表（文件或目录）。
    """
    from skill.run_skill_constructor.runner import run_skill_constructor

    root = Path(get_project_root())
    req = None
    if requirement_paths:
        ps = [root / p.strip() for p in requirement_paths if p and str(p).strip()]
        if len(ps) == 1:
            req = ps[0]
        elif len(ps) > 1:
            req = ps

    out = run_skill_constructor(
        requirement=req,
        requirement_text=(task or "").strip() or None,
    )

    fr = out.get("final_report_path") or ""
    excerpt = ""
    if fr:
        p = Path(fr)
        if p.is_file():
            excerpt = p.read_text(encoding="utf-8", errors="replace")[:4000]

    return {
        "success": out.get("success"),
        "status": out.get("status"),
        "run_id": out.get("run_id"),
        "run_dir": out.get("run_dir"),
        "final_report_path": fr,
        "final_report_excerpt": excerpt,
        "error": out.get("error"),
        "hint": "完整产物见 run_dir 下 requirement.md、skill_plan.md、dev_completion.md、acceptance_report.md 或 tuning.md、code_audit_report.md（验收通过时）、final_skill_report.md 等。",
    }


run_skill_constructor_pipeline = submit_skill_build_to_product
