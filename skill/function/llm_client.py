# =============================================================================
# 主模型 API 调用（与 Run.call_openai_with_tools 对齐，避免 import Run）
# =============================================================================

from __future__ import annotations

import copy
import re
from typing import Any, Dict, List

from Config.api_key_config import get_main_client, get_main_config
from token_consume import token_tracker


def sanitize_tool_name(name: str) -> str:
    if not name or not isinstance(name, str):
        return name
    return re.sub(r"[^a-zA-Z0-9_.-]", "_", name)


def sanitize_tools_for_api(tools: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out = []
    for t in tools:
        t = copy.deepcopy(t)
        if isinstance(t, dict) and t.get("type") == "function" and "function" in t:
            fn = t["function"]
            if isinstance(fn, dict) and "name" in fn:
                fn["name"] = sanitize_tool_name(fn["name"])
        out.append(t)
    return out


def call_openai_with_tools(messages: List[Dict[str, Any]], tools: List[Dict]) -> Any:
    """返回 choices[0].message（含可选 tool_calls）。"""
    c = get_main_client()
    cfg = get_main_config()
    if not c or not cfg.get("model"):
        raise RuntimeError("未配置主模式 API（请在设置中完成 API 配置）")
    response = c.chat.completions.create(
        model=cfg["model"],
        messages=messages,
        tools=sanitize_tools_for_api(tools),
        tool_choice="auto",
    )
    token_tracker.record("skill.llm_client.call_openai_with_tools", response)
    return response.choices[0].message
