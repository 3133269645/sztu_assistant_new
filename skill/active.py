# =============================================================================
# 按 web/data/skill_settings.json 过滤后，供 Master 使用的 Skill 入口与说明
# =============================================================================

from __future__ import annotations

from typing import Any, Dict, List, Tuple

from .registry import discover
from .settings_store import load_skill_settings


def get_master_skill_bundle() -> Tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]], str]:
    """
    返回：(启用的 Skill 入口 tools, 对应 SKILLS_MAP 子集, 注入 Master 的 skills_info 文本)
    未单独配置的 Skill 默认 enabled=True。
    """
    entry_tools, full_map, _ = discover()
    state = load_skill_settings().get("skills", {})

    filtered_tools: List[Dict[str, Any]] = []
    filtered_map: Dict[str, Dict[str, Any]] = {}
    info_lines: List[str] = []

    for t in entry_tools:
        fn = (t.get("function") or {}).get("name", "")
        if not fn:
            continue
        st = state.get(fn, {})
        enabled = st.get("enabled", True)
        if not enabled:
            continue
        filtered_tools.append(t)
        if fn in full_map:
            filtered_map[fn] = full_map[fn]
        desc = (t.get("function") or {}).get("description", "")
        folder = (full_map.get(fn) or {}).get("display_name", fn)
        info_lines.append(f"- **`{fn}`**（{folder}）: {desc}")

    skills_info = (
        "\n".join(info_lines)
        if info_lines
        else "（当前未启用任何 Skill，可在网页「系统设置 → Skill」中开启）"
    )
    return filtered_tools, filtered_map, skills_info
