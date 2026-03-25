# =============================================================================
# 扫描 skill/ 下各子目录，加载 use_manual.py + tool.py，供 Master 动态挂载 Skill
# =============================================================================

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Tuple

SKILL_ROOT = Path(__file__).resolve().parent


def read_folder_config_jsonl(folder: Path) -> Dict[str, Any]:
    """读取 Skill 目录下 config.jsonl，合并所有 JSON 行为一个 dict（供 Web 端展示默认值）。"""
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
        return name or "skill_unnamed"
    return re.sub(r"[^a-zA-Z0-9_.-]", "_", name)


def _load_module(unique: str, path: Path):
    spec = importlib.util.spec_from_file_location(unique, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"无法加载 {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def discover() -> Tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]], str]:
    """
    返回：(Skill 入口的 OpenAI tools 列表, 以规范化函数名为键的 Skill 配置, 注入 Master 的说明文本)
    每个 Skill 配置含：tools, function_registry, return_prompt (可调用或已是 str)
    """
    entry_tools: List[Dict[str, Any]] = []
    skills_map: Dict[str, Dict[str, Any]] = {}
    info_lines: List[str] = []

    for d in sorted(SKILL_ROOT.iterdir(), key=lambda p: p.name):
        if not d.is_dir() or d.name.startswith("_") or d.name == "__pycache__":
            continue
        um_path = d / "use_manual.py"
        tool_path = d / "tool.py"
        if not um_path.is_file() or not tool_path.is_file():
            continue
        uid = f"sk_{abs(hash(d.name)) % 10_000_000}"
        try:
            um = _load_module(f"{uid}_use_manual", um_path)
            tm = _load_module(f"{uid}_tool", tool_path)
        except Exception:
            continue

        raw_name = getattr(um, "name", None)
        if not raw_name:
            continue
        fn_name = _sanitize_tool_name(str(raw_name))
        desc = str(getattr(um, "description", "") or "").strip()

        rp = getattr(um, "return_prompt", None)
        if rp is None and hasattr(um, "prompt"):
            p = getattr(um, "prompt", "")
            rp = (lambda text=str(p): text)
        if rp is None:
            continue
        if not callable(rp):
            text = str(rp)
            rp = lambda t=text: t

        tools = getattr(tm, "tool_description", None)
        if tools is None:
            tools = getattr(tm, "TOOLS", None)
        registry = getattr(tm, "FUNCTION_REGISTRY", None)
        if registry is None:
            registry = getattr(tm, "function_registry", None)
        if not tools or not isinstance(registry, dict):
            continue

        entry_tools.append(
            {
                "type": "function",
                "function": {
                    "name": fn_name,
                    "description": desc or f"Skill：{d.name}",
                    "parameters": {"type": "object", "properties": {}, "required": []},
                },
            }
        )
        skills_map[fn_name] = {
            "tools": list(tools),
            "function_registry": dict(registry),
            "return_prompt": rp,
            "display_name": d.name,
            "folder_path": str(d.resolve()),
        }
        info_lines.append(f"- **`{fn_name}`**（{d.name}）: {desc}")

    skills_info = (
        "\n".join(info_lines)
        if info_lines
        else "（当前未加载任何 Skill）"
    )
    return entry_tools, skills_map, skills_info
