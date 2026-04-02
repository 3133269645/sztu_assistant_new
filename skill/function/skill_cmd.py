# =============================================================================
# 在 skill/ 工作目录下执行 run_cmd（受 Web ALLOWED_CMD_DIRS 约束）
# =============================================================================

from __future__ import annotations

from typing import Any, Dict

from Tool.run_cmd import run_cmd as _run_cmd

SKILL_WORKDIR = "skill"


def run_skill_cmd(command: str, timeout_seconds: int = 120) -> Dict[str, Any]:
    """封装 run_cmd，固定 work_dir 为项目根下的 skill/。"""
    return _run_cmd(command, work_dir=SKILL_WORKDIR, timeout_seconds=timeout_seconds)
