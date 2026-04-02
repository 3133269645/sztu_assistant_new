# =============================================================================
# 测试者 — 工具实现
# =============================================================================

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict

from skill.function.artifacts import read_run_artifact, write_run_artifact
from skill.function.constants import ACCEPTANCE_MD, TUNING_MD
from skill.function.skill_cmd import run_skill_cmd as _run_skill_cmd
from skill.function.skill_fs import read_file as _read_fs


def build_registry(run_dir: Path) -> Dict[str, Callable[..., Any]]:
    _read_allowed = {"requirement.md", "skill_plan.md", "dev_completion.md"}

    def run_skill_cmd(command: str) -> Dict[str, Any]:
        return _run_skill_cmd(command, timeout_seconds=180)

    def read_run_artifact_tool(filename: str) -> Dict[str, Any]:
        r = read_run_artifact(run_dir, filename, _read_allowed)
        if not r.get("success"):
            return r
        return {"success": True, "content": r.get("content", "")}

    def read_file(relative_path: str) -> Dict[str, Any]:
        return _read_fs(relative_path)

    def write_acceptance(content: str) -> Dict[str, Any]:
        return write_run_artifact(run_dir, ACCEPTANCE_MD, content, {ACCEPTANCE_MD})

    def write_tuning(content: str) -> Dict[str, Any]:
        return write_run_artifact(run_dir, TUNING_MD, content, {TUNING_MD})

    return {
        "run_skill_cmd": run_skill_cmd,
        "read_run_artifact": read_run_artifact_tool,
        "read_file": read_file,
        "write_acceptance": write_acceptance,
        "write_tuning": write_tuning,
    }
