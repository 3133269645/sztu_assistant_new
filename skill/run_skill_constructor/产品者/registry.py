# =============================================================================
# 产品者 — 工具实现
# =============================================================================

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict

from skill.function.artifacts import read_run_artifact, write_run_artifact
from skill.function.list_skills import list_existing_skills as _list_skills
from skill.function.skill_cmd import run_skill_cmd as _run_skill_cmd
from skill.function.standard_store import read_skill_standard, write_skill_standard

_ALLOWED_WRITE = {"skill_plan.md", "final_skill_report.md"}
_ALLOWED_READ = {
    "requirement.md",
    "skill_plan.md",
    "dev_completion.md",
    "acceptance_report.md",
    "tuning.md",
    "code_audit_report.md",
}


def build_registry(run_dir: Path) -> Dict[str, Callable[..., Any]]:

    def read_skill_standard_tool() -> Dict[str, Any]:
        text = read_skill_standard()
        return {"success": True, "content": text}

    def write_skill_standard_tool(content: str) -> Dict[str, Any]:
        return write_skill_standard(content)

    def list_existing_skills_tool() -> Dict[str, Any]:
        return _list_skills()

    def run_skill_cmd(command: str) -> Dict[str, Any]:
        return _run_skill_cmd(command)

    def write_artifact(filename: str, content: str) -> Dict[str, Any]:
        return write_run_artifact(run_dir, filename, content, _ALLOWED_WRITE)

    def read_run_artifact_tool(filename: str) -> Dict[str, Any]:
        r = read_run_artifact(run_dir, filename, _ALLOWED_READ)
        if not r.get("success"):
            return r
        return {"success": True, "content": r.get("content", "")}

    return {
        "read_skill_standard": read_skill_standard_tool,
        "write_skill_standard": write_skill_standard_tool,
        "list_existing_skills": list_existing_skills_tool,
        "run_skill_cmd": run_skill_cmd,
        "write_artifact": write_artifact,
        "read_run_artifact": read_run_artifact_tool,
    }
