# =============================================================================
# 项目根、skill 根、run_skill_constructor 会话 runs / pending 目录
# =============================================================================

from __future__ import annotations

from pathlib import Path

from General_functions.utils import get_project_root

PROJECT_ROOT = Path(get_project_root()).resolve()
# 本包位于 skill/function/
SKILL_ROOT = Path(__file__).resolve().parent.parent
RUN_SKILL_CONSTRUCTOR_ROOT = SKILL_ROOT / "run_skill_constructor"
RUNS_ROOT = RUN_SKILL_CONSTRUCTOR_ROOT / "runs"
PENDING_ROOT = RUN_SKILL_CONSTRUCTOR_ROOT / "pending"

STANDARD_FILENAME = "skill_standard.md"


def ensure_runs_root() -> Path:
    RUNS_ROOT.mkdir(parents=True, exist_ok=True)
    return RUNS_ROOT


def run_dir(run_id: str) -> Path:
    return RUNS_ROOT / run_id
