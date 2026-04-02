# =============================================================================
# runs/<id>/ 产物读写与白名单
# =============================================================================

from __future__ import annotations

from pathlib import Path
from typing import Dict, Set


def read_run_artifact(run_dir: Path, filename: str, allowed: Set[str]) -> Dict[str, str]:
    if filename not in allowed:
        return {"success": False, "error": "文件名不在白名单"}
    p = run_dir / filename
    if not p.is_file():
        return {"success": False, "error": f"不存在: {filename}"}
    try:
        return {"success": True, "content": p.read_text(encoding="utf-8", errors="replace")}
    except OSError as e:
        return {"success": False, "error": str(e)}


def write_run_artifact(run_dir: Path, filename: str, content: str, allowed: Set[str]) -> Dict[str, str]:
    if filename not in allowed:
        return {"success": False, "error": f"仅允许写入: {sorted(allowed)}"}
    run_dir.mkdir(parents=True, exist_ok=True)
    p = run_dir / filename
    try:
        p.write_text(content or "", encoding="utf-8")
        return {"success": True, "path": str(p)}
    except OSError as e:
        return {"success": False, "error": str(e)}
