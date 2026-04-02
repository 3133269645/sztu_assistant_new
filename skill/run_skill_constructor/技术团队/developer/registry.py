# =============================================================================
# 开发者 — 工具实现
# =============================================================================

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict

from skill.function.artifacts import read_run_artifact, write_run_artifact
from skill.function.constants import DEV_COMPLETION_MD
from skill.function.skill_cmd import run_skill_cmd as _run_skill_cmd
from skill.function.skill_fs import read_file as _read_fs, write_file as _write_fs

_ALLOWED_READ = {"requirement.md", "skill_plan.md", "tuning.md"}
_ALLOWED_WRITE = {DEV_COMPLETION_MD}


def build_registry(run_dir: Path) -> Dict[str, Callable[..., Any]]:

    def run_skill_cmd(command: str) -> Dict[str, Any]:
        return _run_skill_cmd(command, timeout_seconds=180)

    def read_file(relative_path: str) -> Dict[str, Any]:
        return _read_fs(relative_path)

    def write_file(relative_path: str, content: str) -> Dict[str, Any]:
        return _write_fs(relative_path, content)

    def write_artifact(content: str) -> Dict[str, Any]:
        return write_run_artifact(run_dir, DEV_COMPLETION_MD, content, _ALLOWED_WRITE)

    def read_run_artifact_tool(filename: str) -> Dict[str, Any]:
        r = read_run_artifact(run_dir, filename, _ALLOWED_READ)
        if not r.get("success"):
            return r
        return {"success": True, "content": r.get("content", "")}

    return {
        "run_skill_cmd": run_skill_cmd,
        "read_file": read_file,
        "write_file": write_file,
        "write_artifact": write_artifact,
        "read_run_artifact": read_run_artifact_tool,
    }
