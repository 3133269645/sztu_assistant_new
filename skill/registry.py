# =============================================================================
# 扫描 skill/ 子目录，加载 use_manual.py + tool.py，供 Master 挂载 Skill
# =============================================================================

from __future__ import annotations

import importlib.util
import json
import logging
import re
import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

SKILL_ROOT = Path(__file__).resolve().parent

logger = logging.getLogger(__name__)

# 不参与扫描的目录名
_SKIP_DIRS = frozenset({"function", "__pycache__"})


def _evict_script_modules() -> None:
    for k in list(sys.modules.keys()):
        if k == "script" or k.startswith("script."):
            sys.modules.pop(k, None)


@contextmanager
def _with_skill_dir_first(skill_dir: Path):
    """加载 tool 时：本 Skill 目录在 sys.path 最前，并卸掉上一 Skill 残留的 script 包。"""
    s = str(skill_dir.resolve())
    if s in sys.path:
        sys.path.remove(s)
    sys.path.insert(0, s)
    _evict_script_modules()
    try:
        yield
    finally:
        if s in sys.path:
            try:
                sys.path.remove(s)
            except ValueError:
                pass


def _load_file_module(unique: str, path: Path) -> Any:
    sys.modules.pop(unique, None)
    spec = importlib.util.spec_from_file_location(unique, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"无法加载 {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _return_prompt_from_use_manual(um: Any) -> Optional[Callable[..., Any]]:
    rp = getattr(um, "return_prompt", None)
    if rp is None and hasattr(um, "prompt"):
        p = getattr(um, "prompt", "")
        rp = lambda: str(p)
    if rp is None:
        return None
    if not callable(rp):
        text = str(rp)
        return lambda: text
    return rp


def read_folder_config_jsonl(folder: Path) -> Dict[str, Any]:
    merged: Dict[str, Any] = {}
    p = folder / "config.jsonl"
    if not p.is_file():
        return merged
    try:
        with p.open(encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                row = json.loads(line)
                if isinstance(row, dict):
                    merged.update(row)
    except Exception:
        pass
    return merged


def _sanitize_tool_name(name: str) -> str:
    if not name or not isinstance(name, str):
        return "skill_unnamed"
    return re.sub(r"[^a-zA-Z0-9_.-]", "_", name)


def discover() -> Tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]], str]:
    """返回：(入口 tools 列表, skills_map, skills_info 文本)。"""
    entry_tools: List[Dict[str, Any]] = []
    skills_map: Dict[str, Dict[str, Any]] = {}
    info_lines: List[str] = []

    for skill_dir in sorted(SKILL_ROOT.iterdir(), key=lambda p: p.name):
        if not skill_dir.is_dir() or skill_dir.name.startswith("_"):
            continue
        if skill_dir.name in _SKIP_DIRS:
            continue

        um_path = skill_dir / "use_manual.py"
        tool_path = skill_dir / "tool.py"
        if not um_path.is_file() or not tool_path.is_file():
            continue

        uid = f"sk_{abs(hash(skill_dir.name)) % 10_000_000}"
        try:
            um = _load_file_module(f"{uid}_use_manual", um_path)
            with _with_skill_dir_first(skill_dir):
                tm = _load_file_module(f"{uid}_tool", tool_path)
        except Exception as e:
            logger.warning("discover：跳过「%s」：%s", skill_dir.name, e)
            continue

        name = getattr(um, "name", None)
        if not name:
            continue
        fn_name = _sanitize_tool_name(str(name))
        rp = _return_prompt_from_use_manual(um)
        if rp is None:
            continue

        tools = getattr(tm, "TOOLS", None)
        registry = getattr(tm, "FUNCTION_REGISTRY", None)
        if not isinstance(tools, list) or not isinstance(registry, dict):
            continue

        desc = str(getattr(um, "description", "") or "").strip()
        entry_tools.append(
            {
                "type": "function",
                "function": {
                    "name": fn_name,
                    "description": desc or f"Skill：{skill_dir.name}",
                    "parameters": {"type": "object", "properties": {}, "required": []},
                },
            }
        )
        skills_map[fn_name] = {
            "tools": list(tools),
            "function_registry": dict(registry),
            "return_prompt": rp,
            "display_name": skill_dir.name,
            "folder_path": str(skill_dir.resolve()),
        }
        info_lines.append(f"- **`{fn_name}`**（{skill_dir.name}）: {desc}")

    skills_info = "\n".join(info_lines) if info_lines else "（当前未加载任何 Skill）"
    return entry_tools, skills_map, skills_info
