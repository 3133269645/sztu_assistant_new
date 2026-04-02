# =============================================================================
# 单角色 Agent：tool 循环直至无 tool_calls（对齐 Run.run_sub_agent）
# =============================================================================

from __future__ import annotations

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Dict, List, Optional, Tuple

from skill.function.llm_client import call_openai_with_tools

logger = logging.getLogger(__name__)

# 同一轮内可并行执行的工具（互不依赖、只读或无副作用冲突）
_READ_PARALLEL_TOOL_NAMES = frozenset(
    {
        "read_run_artifact",
        "read_file",
        "read_skill_standard",
        "list_existing_skills",
    }
)


def _clip_result(s: str, limit: int = 14_000) -> str:
    s = s or ""
    if len(s) <= limit:
        return s
    return s[:limit] + "\n\n…（输出过长已截断）"


def run_tool_agent(
    system_prompt: str,
    user_message: str,
    tools: List[Dict[str, Any]],
    function_registry: Dict[str, Callable[..., Any]],
    max_rounds: int = 20,
    *,
    on_event: Optional[Callable[..., Any]] = None,
    phase_label: str = "",
    # 以下为 Skill 构建流水线专用：与 Master 通用 skill_tool 分离，前端单独渲染角色与 I/O
    role_key: str = "",
    role_title: str = "",
    phase_key: str = "",
) -> str:
    msgs: List[Any] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_message},
    ]
    assistant_msg = call_openai_with_tools(msgs, tools)
    msgs.append(assistant_msg)
    rounds = 1

    use_sc = bool(on_event and role_key)

    while getattr(assistant_msg, "tool_calls", None) and rounds < max_rounds:
        if on_event:
            try:
                if use_sc:
                    on_event(
                        "sc_llm_round",
                        role_key,
                        phase_key,
                        rounds,
                        f"{role_title or role_key} · {phase_label or phase_key} · 第 {rounds} 轮（模型请求调用工具）",
                    )
                elif phase_label:
                    on_event("pipeline_phase", phase_label, f"第 {rounds} 轮 · 模型请求调用工具")
            except Exception:
                pass
        tcs = list(assistant_msg.tool_calls or [])
        names = [getattr(getattr(tc, "function", None), "name", "") or "" for tc in tcs]
        parallel_ok = len(tcs) > 1 and all(n in _READ_PARALLEL_TOOL_NAMES for n in names)

        def _run_one(tc) -> Tuple[Any, str, str, str]:
            tool_name = tc.function.name
            try:
                tool_args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                tool_args = {}
            logger.info("run_skill_constructor tool: %s %s", tool_name, str(tool_args)[:200])
            func = function_registry.get(tool_name)
            if func is None:
                result_str = json.dumps({"success": False, "error": f"未知工具: {tool_name}"}, ensure_ascii=False)
            else:
                try:
                    result = func(**tool_args) if isinstance(tool_args, dict) else func()
                    result_str = json.dumps(result, ensure_ascii=False) if not isinstance(result, str) else result
                except Exception as e:
                    logger.exception("run_skill_constructor tool error")
                    result_str = json.dumps({"success": False, "error": str(e)}, ensure_ascii=False)
            return tc, tool_name, tool_args, result_str

        if parallel_ok:
            max_w = min(8, len(tcs))
            with ThreadPoolExecutor(max_workers=max_w) as ex:
                ordered_results = list(ex.map(_run_one, tcs))
        else:
            ordered_results = [_run_one(tc) for tc in tcs]

        for tc, tool_name, tool_args, result_str in ordered_results:
            if on_event:
                try:
                    if use_sc:
                        on_event("sc_tool", role_key, tool_name, tool_args)
                    else:
                        on_event("skill_tool", tool_name, tool_args)
                except Exception:
                    pass
            out = _clip_result(result_str)
            if on_event:
                try:
                    if use_sc:
                        on_event("sc_tool_result", role_key, tool_name, out)
                    else:
                        on_event("skill_tool_result", tool_name, out)
                except Exception:
                    pass
            msgs.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": result_str,
                }
            )
        assistant_msg = call_openai_with_tools(msgs, tools)
        msgs.append(assistant_msg)
        rounds += 1

    content = (getattr(assistant_msg, "content", None) or "").strip()
    return content
