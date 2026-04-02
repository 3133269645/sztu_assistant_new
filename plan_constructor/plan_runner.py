# =============================================================================
# Plan 执行：generate_plan、replan、run_plan_mode 及配套类型与常量
# 依赖通过 PlanRunnerDeps 注入，由 Run 层传入，避免循环引用。
# =============================================================================

import json
import datetime
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, Dict, List, Optional

from . import plan_generate_prompt, replan_prompt
from .tool_description import plan_constructor_tools
from .ask_user import need_user_input_sentinel, execute_ask_user

from skill.active import get_master_skill_bundle


# ---------- 常量 ----------
MAX_PLAN_STEPS = 20
MAX_ITERATIONS_PER_STEP = 8
MAX_STEP_RESULT_CHARS_PER_STEP = 300
MAX_STEP_RESULT_TOTAL_CHARS = 1200


# ---------- 步骤状态与计划结构 ----------
class PlanStepStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    FAILED = "failed"


@dataclass
class PlanStep:
    id: str
    description: str
    status: str = "pending"
    result: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {"id": self.id, "description": self.description, "status": self.status, "result": self.result}


def plan_from_dict(data: Dict[str, Any]) -> Dict[str, Any]:
    """从 LLM 解析的 dict 构建标准 plan 结构（含 status/result）。"""
    goal = data.get("goal", "")
    steps_raw = data.get("steps", [])
    steps = []
    for i, s in enumerate(steps_raw):
        if isinstance(s, dict):
            step = {
                "id": s.get("id", f"step_{i+1}"),
                "description": s.get("description", ""),
                "status": PlanStepStatus.PENDING.value,
                "result": "",
            }
        else:
            step = {"id": f"step_{i+1}", "description": str(s), "status": PlanStepStatus.PENDING.value, "result": ""}
        steps.append(step)
    return {"goal": goal, "steps": steps, "current_index": 0}


def _tool_calls_to_dicts(tool_calls) -> List[Dict[str, Any]]:
    """将 API 返回的 tool_calls 转为可 JSON 序列化的 list of dict。"""
    out = []
    for tc in (tool_calls or []):
        if isinstance(tc, dict):
            out.append(tc)
        elif hasattr(tc, "model_dump"):
            out.append(tc.model_dump())
        else:
            fn = getattr(tc, "function", None)
            out.append({
                "id": getattr(tc, "id", ""),
                "type": getattr(tc, "type", "function"),
                "function": {
                    "name": getattr(fn, "name", ""),
                    "arguments": getattr(fn, "arguments", "{}"),
                }
            })
    return out


def _replan_parse_steps(steps_raw: List[Any]) -> List[Dict[str, Any]]:
    """将 replan 返回的 steps 转为带 status/result 的标准 step 列表。"""
    new_steps = []
    for i, s in enumerate(steps_raw):
        if isinstance(s, dict):
            new_steps.append({
                "id": s.get("id", f"step_replan_{i+1}"),
                "description": s.get("description", ""),
                "status": PlanStepStatus.PENDING.value,
                "result": "",
            })
        else:
            new_steps.append({
                "id": f"step_replan_{i+1}",
                "description": str(s),
                "status": PlanStepStatus.PENDING.value,
                "result": "",
            })
    return new_steps


# ---------- 依赖注入：由 Run 层构造并传入 ----------
@dataclass
class PlanRunnerDeps:
    """Plan/replan/run_plan_mode 所需外部依赖，由 Run 注入。"""
    api_create_with_tools: Callable  # (messages, tools) -> response
    api_simple: Callable             # (messages) -> response
    run_master_iterations: Callable  # (message, max_iter, on_event, user_input, history, allow_ask_user, resume_messages) -> (text, sentinel)
    extract_json_from_text: Callable # (text) -> dict | None
    master_prompt: Any               # .format(...) 的 prompt 模板
    format_history: Callable         # (history) -> str
    logger: Any
    public_base_url: str = "http://127.0.0.1:8000"  # 与 Web 同源，用于提示模型输出完整下载 URL


def generate_plan(
    user_input: str,
    formatted_history: str,
    knowledge_text: str,
    sub_agents_info: str,
    deps: PlanRunnerDeps,
    plan_ask_reply: Optional[str] = None,
    plan_pending_messages: Optional[List[Dict[str, Any]]] = None,
) -> tuple:
    """
    规划阶段：调用 LLM 生成结构化计划；支持 ask_user 工具。
    返回 (plan_dict, None) 成功；(None, sentinel_dict) 需用户输入；(None, None) 解析失败。
    """
    tools = plan_constructor_tools()
    log = deps.logger
    system_content = "你只输出合法 JSON，不要输出任何其他文字或 markdown 标记；若需先向用户询问则调用 ask_user(question)，获回复后再输出计划 JSON。"
    try:
        if plan_ask_reply and plan_pending_messages:
            messages = list(plan_pending_messages)
            last_assistant = messages[-1] if messages else {}
            if last_assistant.get("role") == "assistant" and last_assistant.get("tool_calls"):
                tool_call_id = None
                for tc in last_assistant.get("tool_calls", []):
                    if (tc or {}).get("function", {}).get("name") == "ask_user":
                        tool_call_id = (tc or {}).get("id")
                        break
                if tool_call_id:
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tool_call_id,
                        "content": execute_ask_user("", plan_ask_reply),
                    })
                    resp = deps.api_create_with_tools(messages, tools)
                    msg = resp.choices[0].message
                    content = (msg.content or "").strip()
                    if content:
                        data = deps.extract_json_from_text(content)
                        if data and isinstance(data, dict):
                            plan = plan_from_dict(data)
                            log.info("[Plan] 生成计划成功（续传后）, 共 %s 步", len(plan.get("steps", [])))
                            return (plan, None)
                else:
                    return (None, None)
        else:
            prompt_text = plan_generate_prompt.format(
                user_input=user_input,
                history=formatted_history or "无",
                knowledge=knowledge_text or "无",
                sub_agents_info=sub_agents_info,
            )
            messages = [
                {"role": "system", "content": system_content},
                {"role": "user", "content": prompt_text},
            ]
            resp = deps.api_create_with_tools(messages, tools)
        msg = resp.choices[0].message
        tool_calls = getattr(msg, "tool_calls", None) or []
        for tc in (tool_calls or []):
            if isinstance(tc, dict):
                fn = tc.get("function") or {}
                name = fn.get("name", "")
                args_str = fn.get("arguments") or "{}"
            else:
                fn_obj = getattr(tc, "function", None)
                name = getattr(fn_obj, "name", "")
                args_str = getattr(fn_obj, "arguments", "{}")
            if name == "ask_user":
                try:
                    args = json.loads(args_str) if isinstance(args_str, str) else (args_str or {})
                    question = (args or {}).get("question") or "请补充必要信息以便继续。"
                except Exception:
                    question = "请补充必要信息以便继续。"
                full = messages + [{"role": "assistant", "content": msg.content or None, "tool_calls": _tool_calls_to_dicts(tool_calls)}]
                return (None, need_user_input_sentinel(question, full, {"phase": "generate_plan"}))
        content = (msg.content or "").strip()
        if not content:
            log.warning("[Plan] 模型返回为空")
            return (None, None)
        data = deps.extract_json_from_text(content)
        if not data or not isinstance(data, dict):
            log.warning("[Plan] 解析结果非 dict: %s", type(data))
            return (None, None)
        plan = plan_from_dict(data)
        log.info("[Plan] 生成计划成功, 共 %s 步", len(plan.get("steps", [])))
        return (plan, None)
    except Exception as e:
        log.warning("[Plan] generate_plan 失败: %s", e, exc_info=True)
        return (None, None)


def replan(
    goal: str,
    completed_steps: List[Dict[str, Any]],
    failed_step_id: str,
    failed_step_description: str,
    failure_reason: str,
    deps: PlanRunnerDeps,
    plan_ask_reply: Optional[str] = None,
    plan_pending_messages: Optional[List[Dict[str, Any]]] = None,
) -> tuple:
    """
    根据失败步骤与原因，调用 LLM 输出修订后的剩余步骤列表；支持 ask_user。
    返回 (new_steps, None) 成功；(None, sentinel_dict) 需用户输入；([], None) 失败。
    """
    tools = plan_constructor_tools()
    log = deps.logger
    system_content = "你只输出合法 JSON；若需先向用户询问则调用 ask_user(question)，获回复后再输出修订步骤 JSON。"
    try:
        def _step_result_slice(r: str) -> str:
            r = r or ""
            if len(r) <= MAX_STEP_RESULT_CHARS_PER_STEP:
                return r
            return r[: MAX_STEP_RESULT_CHARS_PER_STEP - 1] + "…"

        completed_text = "\n".join(
            f"- {s.get('id', '')}: {s.get('description', '')} -> 结果: {_step_result_slice(s.get('result', '') or '')}"
            for s in completed_steps
        ) or "无"
        prompt_text = replan_prompt.format(
            goal=goal,
            completed_steps=completed_text,
            failed_step_id=failed_step_id,
            failed_step_description=failed_step_description,
            failure_reason=failure_reason[:500],
        )
        if plan_ask_reply and plan_pending_messages:
            messages = list(plan_pending_messages)
            last_assistant = messages[-1] if messages else {}
            if last_assistant.get("role") == "assistant" and last_assistant.get("tool_calls"):
                tool_call_id = None
                for tc in last_assistant.get("tool_calls", []):
                    if (tc or {}).get("function", {}).get("name") == "ask_user":
                        tool_call_id = (tc or {}).get("id")
                        break
                if tool_call_id:
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tool_call_id,
                        "content": execute_ask_user("", plan_ask_reply),
                    })
                    resp = deps.api_create_with_tools(messages, tools)
                    msg = resp.choices[0].message
                    content = (msg.content or "").strip()
                    if content:
                        data = deps.extract_json_from_text(content)
                        if data and isinstance(data, dict):
                            steps_raw = data.get("steps", [])
                            new_steps = _replan_parse_steps(steps_raw)
                            log.info("[Plan] Replan 成功（续传后）, 新步骤数: %s", len(new_steps))
                            return (new_steps, None)
                else:
                    return ([], None)
        else:
            messages = [
                {"role": "system", "content": system_content},
                {"role": "user", "content": prompt_text},
            ]
            resp = deps.api_create_with_tools(messages, tools)
        msg = resp.choices[0].message
        tool_calls = getattr(msg, "tool_calls", None) or []
        for tc in (tool_calls or []):
            if isinstance(tc, dict):
                fn = tc.get("function") or {}
                name = fn.get("name", "")
                args_str = fn.get("arguments") or "{}"
            else:
                fn_obj = getattr(tc, "function", None)
                name = getattr(fn_obj, "name", "")
                args_str = getattr(fn_obj, "arguments", "{}")
            if name == "ask_user":
                try:
                    args = json.loads(args_str) if isinstance(args_str, str) else (args_str or {})
                    question = (args or {}).get("question") or "请补充必要信息以便继续。"
                except Exception:
                    question = "请补充必要信息以便继续。"
                full = messages + [{"role": "assistant", "content": msg.content or None, "tool_calls": _tool_calls_to_dicts(tool_calls)}]
                sentinel = need_user_input_sentinel(question, full, {
                    "phase": "replan",
                    "replan_ctx": {
                        "goal": goal,
                        "completed_steps": completed_steps,
                        "failed_step_id": failed_step_id,
                        "failed_step_description": failed_step_description,
                        "failure_reason": failure_reason,
                    },
                })
                return (None, sentinel)
        content = (msg.content or "").strip()
        if not content:
            return ([], None)
        data = deps.extract_json_from_text(content)
        if not data or not isinstance(data, dict):
            return ([], None)
        steps_raw = data.get("steps", [])
        new_steps = _replan_parse_steps(steps_raw)
        log.info("[Plan] Replan 成功, 新步骤数: %s", len(new_steps))
        return (new_steps, None)
    except Exception as e:
        deps.logger.warning("[Plan] replan 失败: %s", e, exc_info=True)
        return ([], None)


def _plan_final_summary(plan: Dict[str, Any], user_input: str, deps: PlanRunnerDeps) -> str:
    """根据完整计划与每步结果，调用 LLM 生成面向用户的最终回复。"""
    goal = plan.get("goal", "")
    steps = plan.get("steps", [])
    summary_parts = [f"用户目标：{goal}\n"]
    for i, s in enumerate(steps, 1):
        summary_parts.append(f"步骤{i} ({s.get('id','')}): {s.get('description','')}")
        summary_parts.append(f"  结果: {s.get('result','')}\n")
    summary_text = "\n".join(summary_parts)
    msg = [
        {"role": "system", "content": f"你是深圳技术大学智能学生助手「浪子」。请根据以下计划执行结果，为用户生成一段完整、友好、可直接展示的总结回复。不要在回复中出现「【信息来源：…」等任何形式的来源标注。不要输出 markdown 代码块。凡涉及用户可下载的文件，必须用 `<file>完整URL</file>` 包裹；涉及**图片**时用 `<picture>完整URL</picture>`（规则同 file）。格式：{deps.public_base_url}/api/download?file_path= 加上 URL 编码后的、从项目根起的完整相对路径（勿只写文件名）；不要写磁盘绝对路径。多个附件可在文末逐行一个标签。"},
        {"role": "user", "content": f"用户问题：{user_input}\n\n计划执行结果：\n{summary_text}\n\n请生成最终回复："},
    ]
    resp = deps.api_simple(msg)
    return (resp.choices[0].message.content or "").strip()


def run_plan_mode(
    plan: Dict[str, Any],
    user_input: str,
    history: List[Dict[str, Any]],
    knowledge_text: str,
    user_profile_text: str,
    sub_agents_info: str,
    allowed_workspace_dirs: str,
    deps: PlanRunnerDeps,
    on_event=None,
    on_plan_state_update=None,
    initial_step_index: Optional[int] = None,
    plan_context: Optional[Dict[str, Any]] = None,
    step_ask_reply: Optional[str] = None,
    step_pending_messages: Optional[List[Dict[str, Any]]] = None,
) -> tuple:
    """
    Plan 执行模式：按 plan 的步骤依次执行，每步更新 status/result，失败时可选 replan，最后汇总成最终回复。
    返回 (final_content, None) 或 (None, sentinel) 当需要用户输入时。
    """
    def _emit(event_type, *args):
        if on_event:
            try:
                on_event(event_type, *args)
            except Exception:
                pass

    steps = plan.get("steps", [])
    if initial_step_index is not None:
        plan["current_index"] = initial_step_index
    current_index = plan.get("current_index", 0)
    step_index = current_index
    steps_payload = [{"id": s.get("id", ""), "description": s.get("description", "")} for s in steps]
    _emit("plan_created", plan.get("goal", ""), steps_payload)
    current_time_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    formatted_history = deps.format_history(history) or "无"
    step_resuming = bool(step_ask_reply is not None and step_pending_messages)
    run_master = deps.run_master_iterations

    while step_index < len(steps) and step_index < MAX_PLAN_STEPS:
        step = steps[step_index]
        if not step_resuming:
            _emit("plan_step_start", step.get("id", ""), step_index, step.get("description", ""))
        if step_resuming and step_ask_reply and step_pending_messages:
            last_assistant = step_pending_messages[-1] if step_pending_messages else {}
            tool_call_id = None
            for tc in last_assistant.get("tool_calls", []):
                fn = (tc or {}).get("function") or {}
                if fn.get("name") == "ask_user":
                    tool_call_id = (tc or {}).get("id")
                    break
            if tool_call_id:
                resumed_messages = list(step_pending_messages) + [{
                    "role": "tool",
                    "tool_call_id": tool_call_id,
                    "content": execute_ask_user("", step_ask_reply),
                }]
                result_text, step_sentinel = run_master(
                    [], MAX_ITERATIONS_PER_STEP, on_event, user_input, history,
                    allow_ask_user=True,
                    resume_messages=resumed_messages,
                )
            else:
                deps.logger.warning("[Plan] 续传单步时未找到 ask_user tool_call_id，本步标记为失败")
                result_text, step_sentinel = "(续传异常：未找到 ask_user 调用)", None
            step_resuming = False
        else:
            _parts = []
            _total = 0
            for i, s in enumerate(steps[:step_index]):
                if not s.get("result"):
                    continue
                r = (s.get("result") or "").strip()
                if len(r) > MAX_STEP_RESULT_CHARS_PER_STEP:
                    r = r[: MAX_STEP_RESULT_CHARS_PER_STEP - 1] + "…"
                if _total + len(r) > MAX_STEP_RESULT_TOTAL_CHARS and _parts:
                    r = r[: max(0, MAX_STEP_RESULT_TOTAL_CHARS - _total - 30)] + "…"
                _total += len(r)
                _parts.append(f"- 步骤 {i+1} ({s.get('id', '')}): {s.get('description', '')}\n  结果: {r}")
                if _total >= MAX_STEP_RESULT_TOTAL_CHARS:
                    break
            completed_summary = "\n".join(_parts) if _parts else "无"
            step_instruction = (
                f"【计划监管·单步执行】你作为执行者，只需完成以下计划中的当前步骤。\n"
                f"整体目标：{plan.get('goal', '')}\n"
                f"当前步骤（第 {step_index + 1} 步）：{step.get('description', '')}\n"
                f"已完成步骤及结果（后续步骤可直接使用其中的路径、链接、数据等，勿重复执行）：\n{completed_summary}\n\n"
                f"请使用你可用的工具和子 Agent 完成本步。若执行本步必须用户补充信息（如文件名、偏好、确认等），请调用 ask_user(question) 向用户询问，获回复后继续完成本步。完成后回复本步的**完整执行结果**：必须包含后续步骤可能依赖的关键信息（如文件完整下载 URL、关键数据等），不要只写概括句。凡涉及用户可下载的文件，必须用 `<file>完整URL</file>` 包裹；涉及**图片**时用 `<picture>完整URL</picture>`。整段 URL 须含协议与主机；格式示例：<file>{deps.public_base_url}/api/download?file_path=web%2Fstatic%2Ftemp_docs%2Fxx.docx</file>；图片示例：<picture>{deps.public_base_url}/api/download?file_path=web%2Fstatic%2Ftemp_images%2Fxx.png</picture>（file_path 须 URL 编码，勿只写文件名）。"
            )
            step_message = [
                {"role": "system", "content": deps.master_prompt.format(
                    knowledge=knowledge_text,
                    user_input=user_input,
                    history=formatted_history,
                    current_time=current_time_str,
                    user_profile=user_profile_text,
                    sub_agents_info=sub_agents_info,
                    skills_info=get_master_skill_bundle()[2],
                    allowed_workspace_dirs=allowed_workspace_dirs,
                    public_base_url=deps.public_base_url,
                )},
                {"role": "user", "content": step_instruction},
            ]
            result_text, step_sentinel = run_master(
                step_message, MAX_ITERATIONS_PER_STEP, on_event, user_input, history,
                allow_ask_user=True,
            )
        if step_sentinel:
            step_sentinel["plan"] = plan
            step_sentinel["step_index"] = step_index
            if plan_context is not None:
                step_sentinel["plan_pending_context"] = plan_context
            return (None, step_sentinel)
        is_failed = (
            not result_text
            or "失败" in result_text
            or "无法完成" in result_text
            or "错误：" in result_text
            or "报错" in result_text
        )
        step["result"] = result_text or "(未得到明确结果)"
        step["status"] = PlanStepStatus.FAILED.value if is_failed else PlanStepStatus.DONE.value
        plan["current_index"] = step_index + 1
        full_result = step["result"]
        preview_result = full_result[:100] + ("…" if len(full_result) > 100 else "")
        _emit("plan_step_done", step.get("id", ""), step["status"], preview_result, full_result)
        if on_plan_state_update:
            try:
                on_plan_state_update(plan)
            except Exception:
                pass

        if is_failed:
            replan_steps, replan_sentinel = replan(
                plan.get("goal", ""),
                [s for s in steps[:step_index] if s.get("status") == PlanStepStatus.DONE.value],
                step.get("id", ""),
                step.get("description", ""),
                step.get("result", ""),
                deps=deps,
            )
            if replan_sentinel:
                replan_sentinel["plan"] = plan
                replan_sentinel["step_index"] = step_index
                if plan_context is not None:
                    replan_sentinel["plan_pending_context"] = plan_context
                return (None, replan_sentinel)
            if replan_steps:
                plan["steps"] = steps[:step_index] + replan_steps
                steps = plan["steps"]
                replan_payload = [{"id": s.get("id", ""), "description": s.get("description", "")} for s in replan_steps]
                _emit("plan_replan", step_index, replan_payload)
            else:
                step_index += 1
        else:
            step_index += 1

    final_content = _plan_final_summary(plan, user_input, deps)
    _emit("plan_finished", final_content[:500])
    return (final_content, None)
