# =============================================================================
# 主程序入口：智能助手主循环、子 Agent 路由、通用工具调用与知识库写入
# =============================================================================

import json
import re
import copy
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict, List, Optional
import os
import datetime
from openai import OpenAI
from Config import config as config_module
from Config.config import MAX_WORKERS, JIAODIAN_START_PAGE, load_overrides
from Config.api_key_config import (
    get_main_client,
    get_fast_client,
    get_simple_client,
    get_main_config,
    get_fast_config,
    get_simple_config,
    get_public_app_base_url,
)
from Logs.logs import setup_logging, init_app_logging
from token_consume import token_tracker

# 初始化应用级日志，使各子模块的 logger 也能输出到控制台与 Logs/log/app_*.log
init_app_logging()

from Tool.Google_search import google_search
from Tool.image_ocr import analyze_image
from Tool.python_code import execute_python_code
from Tool.run_cmd import run_cmd, get_workspace_folder_tree, get_allowed_workspace_hint_text
from Tool.run_pip import run_pip
from Tool.tools_description import tools_description
from rag.search_knowledge_base import search_knowledge_base, add_item_to_index
from Tool.content_summarizer import summarize_dialogue
from rag.knowledge_store import parse_summary_to_qa, add_item as store_add_item
from profile.profile_manager import get_profile_text, get_profile_dict
from sub_agents.campus_info import campus_info
from sub_agents.student_service import student_service
from sub_agents.doc_assistant import doc_assistant
from sub_agents.diagram_agent import diagram_agent
from sub_agents.skill_constructor import skill_constructor
from sub_agents.campus_info.scripty_jiaodian import run_sztu_news_spider_incremental
from prompt.Master_prompt import master_prompt
from skill.active import get_master_skill_bundle
from prompt.Fast_prompt import fast_prompt
from plan_constructor.ask_user import need_user_input_sentinel, execute_ask_user
from plan_constructor.tool_description import plan_constructor_tools
from plan_constructor.plan_runner import (
    PlanRunnerDeps,
    generate_plan,
    replan,
    run_plan_mode,
)
from prompt.user_input_intention_classify import user_input_intention_classify
from prompt.Knowledge_base_factor_selection_prompt import Knowledge_base_factor_selection_prompt
from prompt.Query_recommend import recommended_questions_prompt
from General_functions.utils import (
    format_history,
    extract_json_from_text,
    build_time_info,
    build_profile_info,
    log_execution_summary,
)
from web_session.topics import (
    append_assistant_for_topic,
    append_user_for_topic,
    resolve_web_session_topic_id,
    topic_openai_history,
)

logger = setup_logging()

# 命令行交互：按话题写入 data/web_session_topics/<hash>.json，与 Web 端逻辑一致
CLI_TOPIC_SESSION_ID = "cli_local"

# 知识库索引在首次检索/写入时由 rag.search_knowledge_base.ensure_knowledge_index_loaded() 构建，避免启动阻塞

# 通用工具注册表：主循环中可直接调用的工具（搜索、OCR、执行代码等）
TOOL_FUNCTIONS = {
    "google_search": google_search,
    "analyze_image": analyze_image,
    "execute_python_code": execute_python_code,
    "run_cmd": run_cmd,
    "run_pip": run_pip,
    "get_workspace_folder_tree": get_workspace_folder_tree,
}

# 子 Agent 注册表：按名称路由到对应子 Agent，在独立上下文中执行
sub_agents_map = {
    campus_info["name"]: campus_info,
    student_service["name"]: student_service,
    doc_assistant["name"]: doc_assistant,
    diagram_agent["name"]: diagram_agent,
    skill_constructor["name"]: skill_constructor,
}

def build_sub_agents_info() -> str:
    """从子 Agent 注册表动态生成可用子 Agent 的说明文本，注入到主提示词中。"""
    lines = []
    for idx, (agent_name, agent_config) in enumerate(sub_agents_map.items(), start=1):
        lines.append(f"{idx}. **`{agent_name}`**: {agent_config['description']}")
    return "\n".join(lines)


def call_openai_simple(messages: List[Dict[str, Any]]):
    """仅文本对话的 API 调用，用于意图分类、知识库分类、推荐问题等简单定性任务，不携带 tools。"""
    c = get_simple_client()
    cfg = get_simple_config()
    if not c or not cfg.get("model"):
        raise RuntimeError("未配置简单任务 API（请在设置中完成 API 配置）")
    resp = c.chat.completions.create(
        model=cfg["model"],
        messages=messages,
    )
    token_tracker.record("Run.call_openai_simple", resp)
    return resp


def _sanitize_tool_name(name: str) -> str:
    """将工具名规范为 API 允许的字符：仅 [a-zA-Z0-9_.-]。"""
    if not name or not isinstance(name, str):
        return name
    return re.sub(r"[^a-zA-Z0-9_.-]", "_", name)


def _sanitize_tools_for_api(tools: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """深拷贝 tools 并将每个 function.name 规范为 API 允许格式，避免 400 invalid tools[].name。"""
    out = []
    for t in tools:
        t = copy.deepcopy(t)
        if isinstance(t, dict) and t.get("type") == "function" and "function" in t:
            fn = t["function"]
            if isinstance(fn, dict) and "name" in fn:
                fn["name"] = _sanitize_tool_name(fn["name"])
        out.append(t)
    return out


def call_openai_simple_with_tools(messages: List[Dict[str, Any]], tools: List[Dict[str, Any]]):
    """与 call_openai_simple 同 client，但携带 tools，用于 plan/replan 中 ask_user。"""
    c = get_simple_client()
    cfg = get_simple_config()
    if not c or not cfg.get("model"):
        raise RuntimeError("未配置简单任务 API（请在设置中完成 API 配置）")
    resp = c.chat.completions.create(
        model=cfg["model"],
        messages=messages,
        tools=_sanitize_tools_for_api(tools),
        tool_choice="auto",
    )
    token_tracker.record("Run.call_openai_simple_with_tools", resp)
    return resp


def call_openai_fast(messages: List[Dict[str, Any]]):
    """Fast 模式专用的 API 调用。"""
    c = get_fast_client()
    cfg = get_fast_config()
    if not c or not cfg.get("model"):
        raise RuntimeError("未配置 Fast 模式 API（请在设置中完成 API 配置）")
    resp = c.chat.completions.create(
        model=cfg["model"],
        messages=messages,
    )
    token_tracker.record("Run.call_openai_fast", resp)
    return resp


def call_openai(messages: List[Dict[str, Any]]):
    """主循环中的 API 调用，携带通用 tools 与子 Agent 入口定义。"""
    c = get_main_client()
    cfg = get_main_config()
    if not c or not cfg.get("model"):
        raise RuntimeError("未配置主模式 API（请在设置中完成 API 配置）")
    resp = c.chat.completions.create(
        model=cfg["model"],
        messages=messages,
        tools=_sanitize_tools_for_api(tools_description),
        tool_choice="auto",
    )
    token_tracker.record("Run.call_openai", resp)
    return resp


def _master_tools_with_skills() -> List[Dict[str, Any]]:
    """通用工具 + 子 Agent + Skill 入口（不含 Plan 的 ask_user）；Skill 受网页开关过滤。"""
    skill_tools, _, _ = get_master_skill_bundle()
    return list(tools_description) + list(skill_tools)


def call_openai_master_dynamic(messages: List[Dict[str, Any]], tools: List[Dict[str, Any]]):
    """Master 主循环用：使用调用方传入的 tools 列表（已含 Skill 入口或 Skill 内工具）。"""
    c = get_main_client()
    cfg = get_main_config()
    if not c or not cfg.get("model"):
        raise RuntimeError("未配置主模式 API（请在设置中完成 API 配置）")
    resp = c.chat.completions.create(
        model=cfg["model"],
        messages=messages,
        tools=_sanitize_tools_for_api(tools),
        tool_choice="auto",
    )
    token_tracker.record("Run.call_openai_master_dynamic", resp)
    return resp


def _tools_for_plan_step() -> List[Dict[str, Any]]:
    """Plan 单步执行时使用的工具：Master 工具 + ask_user，便于步骤执行中需要用户补充时通过 function call 伪打断。"""
    return _master_tools_with_skills() + plan_constructor_tools()


def call_openai_plan_step(messages: List[Dict[str, Any]]):
    """Plan 单步执行时的 API 调用，携带 Master 工具 + ask_user，用于步骤执行中可调用 ask_user 向用户询问。"""
    c = get_main_client()
    cfg = get_main_config()
    if not c or not cfg.get("model"):
        raise RuntimeError("未配置主模式 API（请在设置中完成 API 配置）")
    resp = c.chat.completions.create(
        model=cfg["model"],
        messages=messages,
        tools=_sanitize_tools_for_api(_tools_for_plan_step()),
        tool_choice="auto",
    )
    token_tracker.record("Run.call_openai_plan_step", resp)
    return resp


def call_openai_with_tools(messages: List[Dict[str, Any]], tools: List[Dict]):
    """在技能内部调用 API，使用该技能自己的 tools 定义。"""
    c = get_main_client()
    cfg = get_main_config()
    if not c or not cfg.get("model"):
        raise RuntimeError("未配置主模式 API（请在设置中完成 API 配置）")
    response = c.chat.completions.create(
        model=cfg["model"],
        messages=messages,
        tools=tools,
        tool_choice="auto",
    )
    token_tracker.record("Run.call_openai_with_tools", response)
    return response.choices[0].message


def get_recommended_questions(
    user_input: str,
    current_reply: str,
    history: str,
    knowledge_text: str,
    user_profile_text: str,
    mode: str = "pro",
) -> List[str]:
    """
    根据当前用户输入、助手回复、历史、个人信息与检索知识，调用模型生成 3 个推荐追问。
    返回最多 3 个字符串的列表，解析失败或异常时返回空列表。
    mode: "fast" 时使用 call_openai_fast，否则使用 call_openai_simple。
    """
    logger.info("[问题推荐] 进入 get_recommended_questions, mode=%s", mode)
    try:
        prompt_text = recommended_questions_prompt.format(
            user_input=user_input,
            current_reply=current_reply,
            history=history,
            user_profile=user_profile_text,
            knowledge=knowledge_text,
        )
        msg = [
            {"role": "system", "content": "你只输出合法 JSON，不要输出任何其他文字或 markdown 标记。"},
            {"role": "user", "content": prompt_text},
        ]
        if mode == "fast":
            resp = call_openai_fast(msg)
        else:
            resp = call_openai_simple(msg)
        content = (resp.choices[0].message.content or "").strip()
        logger.info("[问题推荐] 模型返回 content 长度=%s, 前200字: %s", len(content), (content or "")[:200])
        if not content:
            logger.warning("[问题推荐] 模型返回为空，返回空列表")
            return []
        data = extract_json_from_text(content)
        questions = data.get("questions") if isinstance(data, dict) else data
        if isinstance(questions, list):
            result = [str(q).strip() for q in questions if str(q).strip()][:3]
            logger.info("[问题推荐] 解析成功，推荐问题数量=%s, 内容=%s", len(result), result)
            return result
        logger.warning("[问题推荐] 解析后 questions 非列表: type=%s, value=%s", type(questions), questions)
        return []
    except Exception as e:
        logger.warning("[问题推荐] 获取推荐问题失败: %s", e, exc_info=True)
        return []


# ---------- 子 Agent 执行器 ----------

def run_sub_agent(agent_name: str, agent_config: dict, user_message: str, history: List[Dict[str, Any]], on_event=None, user_profile: Optional[Dict[str, str]] = None, task: Optional[str] = None) -> str:
    """
    在独立上下文中执行指定子 Agent，循环处理模型的 tool_calls 直至返回纯文本。
    task：Master Agent 下发的具体任务指令，若提供则优先作为子 Agent 的用户消息。
    user_profile：用户个人信息（学号、密码等），供需登录的子 Agent（如 student_service）使用。
    """
    def _emit(event_type, *args):
        if on_event:
            try:
                on_event(event_type, *args)
            except Exception:
                pass

    # 优先使用 Master 下发的 task 指令，否则回退到原始用户输入
    effective_message = task if task else user_message
    logger.info(f"子 Agent 启动: {agent_name}, task: {task}")

    # 构建时间与学期信息
    time_info = build_time_info(user_profile)

    # 若为教务类子 Agent，将用户个人信息与时间信息注入 system prompt
    agent_prompt = (agent_config["prompt"] or "").replace(
        "__PUBLIC_APP_BASE_URL__", get_public_app_base_url()
    ).replace("__ALLOWED_CMD_DIRS_HINT__", get_allowed_workspace_hint_text())
    if user_profile and agent_name == "student_service":
        agent_prompt = agent_prompt + build_profile_info(user_profile) + time_info
    else:
        agent_prompt = agent_prompt + time_info

    msgs = [
        {"role": "system", "content": agent_prompt},
        *history,
        {"role": "user", "content": effective_message},
    ]

    round_num = 0
    assistant_msg = call_openai_with_tools(msgs, agent_config["tools"])
    msgs.append(assistant_msg)
    round_num += 1

    if assistant_msg.tool_calls:
        logger.info(f"第{round_num}轮 → 模型请求调用工具: {len(assistant_msg.tool_calls)}个")
    else:
        logger.info(f"第{round_num}轮 → 模型直接回复")

    while assistant_msg.tool_calls:
        for tool_call in assistant_msg.tool_calls:
            tool_name = tool_call.function.name
            tool_args = json.loads(tool_call.function.arguments)
            logger.info("执行子 Agent 工具: %s, 参数: %s", tool_name, tool_args)

            _emit("skill_tool", tool_name, tool_args)
            result = agent_config["function_registry"][tool_name](**tool_args)
            result_str = json.dumps(result, ensure_ascii=False)
            _emit("skill_tool_result", tool_name, result_str)
            msgs.append({
                "role": "tool",
                "tool_call_id": tool_call.id,
                "content": result_str,
            })

        assistant_msg = call_openai_with_tools(msgs, agent_config["tools"])
        msgs.append(assistant_msg)
        round_num += 1

        if assistant_msg.tool_calls:
            logger.info(f"第{round_num}轮 → 模型继续调用工具")
        else:
            logger.info(f"第{round_num}轮 → 模型最终回复")

    logger.info(f"子 Agent 结束: {agent_name}, 共 {round_num} 轮")
    return assistant_msg.content


# ---------- 通用工具执行 ----------

def execute_tool_call(tool_call) -> Dict[str, Any]:
    """解析并执行主循环中的单次通用工具调用，返回 tool 消息格式。"""
    function_name = tool_call.function.name
    raw_arguments = tool_call.function.arguments or "{}"
    function_args = json.loads(raw_arguments)

    func = TOOL_FUNCTIONS.get(function_name)
    logger.info("• 调用通用工具: %s", function_name)
    logger.info("• 参数: %s", function_args)

    result_data = func(**function_args)
    result_payload = {
        "success": True,
        "data": result_data,
    }
    logger.info("• 结果: %s", str(result_payload)[:200])

    return {
        "role": "tool",
        "tool_call_id": tool_call.id,
        "content": json.dumps(result_payload, ensure_ascii=False),
    }


def _is_skill_constructor_inner_tool(name: str) -> bool:
    """构建 Skill 流水线的内层工具（新旧名并存，便于续传会话）。"""
    return name in ("submit_skill_build_to_product", "run_skill_constructor")


def execute_skill_tool_call(
    tool_call,
    registry: Dict[str, Any],
    on_event: Optional[Any] = None,
) -> Dict[str, Any]:
    """执行当前 Skill 上下文中的工具（仅 function_registry 内）。"""
    function_name = tool_call.function.name
    raw_arguments = tool_call.function.arguments or "{}"
    function_args = json.loads(raw_arguments)
    func = registry.get(function_name)
    logger.info("• 调用 Skill 内工具: %s", function_name)
    logger.info("• 参数: %s", function_args)
    if not func:
        payload = {"success": False, "error": f"未知 Skill 工具: {function_name}"}
        return {
            "role": "tool",
            "tool_call_id": tool_call.id,
            "content": json.dumps(payload, ensure_ascii=False),
        }
    # 流水线内含多轮模型与工具，需把 Master 的 SSE 回调传入以便思考链路展示（与子 Agent 的 skill_tool 一致）
    if _is_skill_constructor_inner_tool(function_name) and on_event is not None:
        result_data = func(**function_args, on_event=on_event)
    else:
        result_data = func(**function_args)
    result_payload = {"success": True, "data": result_data}
    logger.info("• Skill 工具结果: %s", str(result_payload)[:200])
    return {
        "role": "tool",
        "tool_call_id": tool_call.id,
        "content": json.dumps(result_payload, ensure_ascii=False),
    }


def _tool_calls_to_dicts(tool_calls) -> List[Dict[str, Any]]:
    """将 API 返回的 tool_calls 转为可 JSON 序列化的 list of dict，便于存入 sentinel 并续传。"""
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


def _run_master_iterations(
    message: List[Dict[str, Any]],
    max_iterations: int,
    on_event,
    user_input: str,
    history: List[Dict[str, Any]],
    allow_ask_user: bool = False,
    resume_messages: Optional[List[Dict[str, Any]]] = None,
) -> tuple:
    """
    执行 Master 的迭代循环：调用模型、处理 tool_calls（子 Agent + 通用工具），直到模型返回纯文本或达到迭代上限。
    由 run_master_agent（正常模式）和 run_plan_mode（计划模式下的单步执行）共用；Plan 只做监管，真正做事的是 Master。
    返回 (result_text, None) 正常结束；(None, ask_sentinel) 当 allow_ask_user 且模型调用了 ask_user 时，由上层发 plan_ask_user 并续传。
    allow_ask_user：Plan 单步执行时为 True，使用带 ask_user 的 tools，模型可调用 ask_user 实现伪打断。
    resume_messages：续传时当前步骤的完整消息列表（已含 tool result），从该列表继续迭代。
    """
    def _emit(event_type, *args):
        if on_event:
            try:
                on_event(event_type, *args)
            except Exception:
                pass

    if resume_messages is not None:
        message = list(resume_messages)

    user_profile_dict = get_profile_dict()
    _, skills_map_active, _ = get_master_skill_bundle()
    plan_suffix = copy.deepcopy(plan_constructor_tools()) if allow_ask_user else []
    base_master_tools = copy.deepcopy(list(_master_tools_with_skills()) + plan_suffix)
    current_tools = base_master_tools
    skill_active = False
    current_skill_registry: Dict[str, Any] = {}

    for iteration in range(1, max_iterations + 1):
        logger.info("• 第 %s 轮迭代:", iteration)
        _emit("iteration", iteration)
        response = call_openai_master_dynamic(message, current_tools)
        assistant_msg = response.choices[0].message
        tool_calls_raw = assistant_msg.tool_calls or []
        tool_calls_dicts = _tool_calls_to_dicts(tool_calls_raw)
        conversation = {
            "role": assistant_msg.role,
            "content": assistant_msg.content,
        }
        if tool_calls_dicts:
            conversation["tool_calls"] = tool_calls_dicts
        message.append(conversation)
        if not tool_calls_raw:
            return ((assistant_msg.content or "").strip(), None)

        # Plan 单步中若模型调用了 ask_user：不执行任何工具，直接返回 sentinel，由上层发 plan_ask_user，实现伪打断
        if allow_ask_user:
            for tc in tool_calls_raw:
                name = getattr(getattr(tc, "function", None), "name", "") or (tc.get("function", {}).get("name") if isinstance(tc, dict) else "")
                if name == "ask_user":
                    try:
                        args = getattr(getattr(tc, "function", None), "arguments", "{}") or (tc.get("function", {}).get("arguments", "{}") if isinstance(tc, dict) else "{}")
                        if isinstance(args, str):
                            args = json.loads(args)
                        question = (args or {}).get("question") or "请补充必要信息以便继续。"
                    except Exception:
                        question = "请补充必要信息以便继续。"
                    sentinel = need_user_input_sentinel(question, message, {"phase": "run_plan_step"})
                    logger.info("[Plan] 单步执行中模型调用 ask_user，暂停并等待用户补充: %s", question[:80])
                    return (None, sentinel)

        def _tc_name(t):
            if isinstance(t, dict):
                return (t.get("function") or {}).get("name", "")
            return getattr(getattr(t, "function", None), "name", "")

        def _tc_id(t):
            return t.get("id", "") if isinstance(t, dict) else getattr(t, "id", "")

        def _tc_args(t):
            raw = (t.get("function") or {}).get("arguments", "{}") if isinstance(t, dict) else getattr(getattr(t, "function", None), "arguments", "{}")
            return raw if isinstance(raw, str) else json.dumps(raw)

        logger.info("• 调用请求: %s 个", len(tool_calls_raw))
        skill_entry_calls: List[Any] = []
        agent_calls: List[Any] = []
        tool_only_calls: List[Any] = []
        skill_leaf_calls: List[Any] = []
        unknown_calls: List[Any] = []
        for tc in tool_calls_raw:
            n = _tc_name(tc)
            # 已进入某 Skill 时须优先匹配「本 Skill 内工具」（如 submit_skill_build_to_product）
            # 若先判断 skills_map，会反复走「激活 Skill」而不执行 FUNCTION_REGISTRY。
            if skill_active and n in current_skill_registry:
                skill_leaf_calls.append(tc)
            elif n in skills_map_active:
                skill_entry_calls.append(tc)
            elif not skill_active and n in sub_agents_map:
                agent_calls.append(tc)
            elif not skill_active and n in TOOL_FUNCTIONS:
                tool_only_calls.append(tc)
            else:
                unknown_calls.append(tc)

        for tc in skill_entry_calls:
            conf = skills_map_active[_tc_name(tc)]
            rp = conf.get("return_prompt")
            try:
                prompt_text = rp() if callable(rp) else str(rp)
            except Exception as e:
                prompt_text = f"(Skill 提示词加载失败: {e})"
            logger.info("• 激活 Skill，返回专用提示词: %s", _tc_name(tc))
            _emit(
                "skill",
                _tc_name(tc),
                "Skill 入口：已加载本插件专用工具（思考链路后续将展示各步工具调用与结果）",
            )
            message.append({
                "role": "tool",
                "tool_call_id": _tc_id(tc),
                "content": prompt_text,
            })
            skill_active = True
            current_skill_registry = conf["function_registry"]
            current_tools = copy.deepcopy(conf["tools"]) + copy.deepcopy(plan_suffix)

        for tc in agent_calls:
            agent_name = _tc_name(tc)
            agent_args = json.loads(_tc_args(tc))
            agent_task = agent_args.get("task", "")
            agent_file = agent_args.get("file_path", "")
            if agent_file:
                agent_task += f"\n[文件路径: {agent_file}]"
            logger.info("• 路由到子 Agent: %s, task: %s", agent_name, agent_task)
            _emit("skill", agent_name, agent_task)
            result_text = run_sub_agent(
                agent_name, sub_agents_map[agent_name], user_input, history,
                on_event=on_event, user_profile=user_profile_dict, task=agent_task
            )
            _emit("skill_result", agent_name, result_text or "")
            message.append({
                "role": "tool",
                "tool_call_id": _tc_id(tc),
                "content": result_text,
            })
        if tool_only_calls:
            for tc in tool_only_calls:
                _emit("tool", _tc_name(tc), json.loads(_tc_args(tc)))
            max_workers = min(MAX_WORKERS, len(tool_only_calls)) or 1
            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                future_to_tc = {executor.submit(execute_tool_call, tc): tc for tc in tool_only_calls}
                for future in as_completed(future_to_tc):
                    tc = future_to_tc[future]
                    tool_message = future.result()
                    _emit("tool_result", _tc_name(tc), tool_message.get("content", ""))
                    message.append(tool_message)

        if skill_leaf_calls:
            for tc in skill_leaf_calls:
                n = _tc_name(tc)
                try:
                    args_obj = json.loads(_tc_args(tc))
                except Exception:
                    args_obj = {}
                # 与「调度子 Agent skill_constructor」一致：多模型流水线走 skill + 内层 skill_tool，而非单层「通用工具」
                if _is_skill_constructor_inner_tool(n):
                    raw = (args_obj.get("task") or "").strip()
                    preview = (raw[:400] + "…") if len(raw) > 400 else raw
                    _emit("skill", "skill_constructor", preview or "（构建 Skill）")
                else:
                    _emit("tool", n, args_obj)
            # Playwright 同步 API 必须在创建它的同一线程使用；ThreadPoolExecutor 会换线程，触发
            # "cannot switch to a different thread (which happens to have exited)"（如 browser_automation）。
            # Skill 内工具改为在当前线程顺序执行。
            for tc in skill_leaf_calls:
                tool_message = execute_skill_tool_call(
                    tc,
                    current_skill_registry,
                    _emit if _is_skill_constructor_inner_tool(_tc_name(tc)) else None,
                )
                nm = _tc_name(tc)
                if _is_skill_constructor_inner_tool(nm):
                    _emit("skill_result", "skill_constructor", tool_message.get("content", ""))
                else:
                    _emit("tool_result", nm, tool_message.get("content", ""))
                message.append(tool_message)

        for tc in unknown_calls:
            err = json.dumps(
                {"success": False, "error": f"当前上下文不可用工具: {_tc_name(tc)}"},
                ensure_ascii=False,
            )
            logger.warning("• 无法路由的工具调用: %s", _tc_name(tc))
            message.append({
                "role": "tool",
                "tool_call_id": _tc_id(tc),
                "content": err,
            })

    logger.info("• 达到最大迭代次数 (%s)，请求最终回答。", max_iterations)
    _pub = get_public_app_base_url()
    message.append({
        "role": "user",
        "content": (
            "请基于以上工具调用结果，为用户提供准确、完整的回答。"
            "若涉及可下载文件，使用 `<file>完整可访问 URL</file>`；若涉及生成的图片（任意常见图片格式），使用 `<picture>完整可访问 URL</picture>`，规则与 file 相同。"
            f"本站下载形如 `{_pub}/api/download?file_path=` + 对「相对项目根的真实路径」做 URL 编码。"
        ),
    })
    final_response = call_openai_master_dynamic(message, current_tools)
    return ((final_response.choices[0].message.content or "").strip(), None)


def write_to_knowledge_base(user_input: str, assistant_response: str):
    """
    根据用户问题与助手回复，经分类与摘要后写入对应知识库文件（School/Personal/Other）。
    若分类为 None 则跳过写入，返回 False；否则写入并返回 True。
    """
    logger.info("识别结果长度: %s", len(assistant_response))

    try:
        c = get_simple_client()
        cfg = get_simple_config()
        if not c or not cfg.get("model"):
            raise RuntimeError("未配置简单任务 API（请在设置中完成 API 配置）")
        prompt = Knowledge_base_factor_selection_prompt.format(question=user_input, search_content=assistant_response)
        response = c.chat.completions.create(
            model=cfg["model"],
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": user_input},
            ],
        )
        token_tracker.record("Run.write_to_knowledge_base.classify", response)
    except Exception as e:
        logger.error("知识库分类 API 调用失败: %s", e)
        raise e

    base_name = response.choices[0].message.content.strip()
    logger.info("• 知识库识别结果: %s", base_name)
    if "None" in base_name:
        logger.info("当前内容无需进行记录")
        return False

    # 按分类结果选择知识库类别
    if "School" in base_name:
        category = "School"
    elif "Personal" in base_name:
        category = "Personal"
    else:
        category = "Other"
    logger.info("• 分类结果: %s", base_name)

    logger.info("正在生成知识库摘要...")
    c = get_simple_client()
    cfg = get_simple_config()
    if not c or not cfg.get("model"):
        logger.warning("未配置简单任务 API，跳过摘要写入")
        return False
    summary = summarize_dialogue(user_input, assistant_response, c, cfg["model"])
    if not summary:
        logger.warning("摘要生成为空，跳过写入")
        return False

    logger.info("• 摘要生成成功")
    question, answer, keywords = parse_summary_to_qa(summary)
    if not question and not answer:
        question = summary
        answer = ""
        keywords = ""

    item_id = store_add_item(category, question, answer, keywords)
    logger.info("• 已写入 JSONL，item_id: %s", item_id)

    try:
        add_item_to_index(category, item_id, question, answer, keywords)
    except Exception as e:
        logger.warning("索引更新失败（下次启动将自动重建）: %s", e)

    return True


# ---------- 主 Agent 循环 ----------

def run_master_agent(
    user_input: str,
    history: List[Dict[str, Any]] = None,
    max_iterations: int = 10,
    on_event=None,
    on_plan_state_update=None,
    use_plan_mode: bool = False,
    mode: str = "pro",
    plan_user_reply: Optional[str] = None,
    plan_pending_ask: Optional[Dict[str, Any]] = None,
) -> str:
    """
    执行智能助手主循环：先做意图分类与知识库检索，再根据 mode 选择 Fast / Pro / Plan。
    plan_user_reply / plan_pending_ask：Plan 模式下的续传，收到用户对 ask_user 的回复后继续同一轮思考链路。
    """
    load_overrides()  # 每次请求前应用 Web 端保存的配置覆盖
    if use_plan_mode and mode == "pro":
        mode = "plan"
    def _emit(event_type, *args):
        if on_event:
            try:
                on_event(event_type, *args)
            except Exception:
                pass

    if history is None:
        history = []
    public_base_url = get_public_app_base_url()
    start_time = time.time()
    total_prompt_tokens = 0
    total_completion_tokens = 0
    total_tokens = 0
    api_call_count = 0

    logger.info("• 用户查询: %s", user_input)
    logger.info("==" * 60)

    formatted_history = format_history(history)

    # Plan 续传：跳过意图分类与知识库检索，直接用缓存的上下文进入续传分支
    is_plan_continuation = (mode == "plan" or use_plan_mode) and plan_pending_ask is not None and plan_user_reply is not None
    if is_plan_continuation:
        ctx = plan_pending_ask.get("plan_pending_context") or {}
        formatted_history = ctx.get("formatted_history") or format_history(ctx.get("history", history))
        knowledge_text = ctx.get("knowledge_text", "")
        user_profile_text = ctx.get("user_profile_text") or get_profile_text()
        sub_agents_info = ctx.get("sub_agents_info") or build_sub_agents_info()
        try:
            allowed_workspace_dirs = get_allowed_workspace_hint_text()
        except Exception:
            allowed_workspace_dirs = "项目根及 Web「工具设置」中允许的目录；run_cmd 为通用终端，越界时工具会提示再调整。"
        current_time = datetime.datetime.now()
        logger.info("[Plan] 续传：跳过意图与知识库，直接进入 Plan 续传")
    else:
        # 调用大模型进行用户意图分类
        message = [
            {"role": "system", "content": user_input_intention_classify.format(
                user_input=user_input,
                history=formatted_history
            )},
            {"role": "user", "content": user_input},
        ]
        if mode == "fast":
            intent_resp = call_openai_fast(message)
        else:
            intent_resp = call_openai_simple(message)
        raw_intent = intent_resp.choices[0].message.content if intent_resp and intent_resp.choices else "Other"
        user_intention = (raw_intent or "Other").strip().rstrip(".")
        _emit("intent", user_intention)

        # 根据意图与历史检索知识库，取 top_k 条（embedding + 向量召回 + BM25 重排候选）
        logger.info("• 意图分类: %s", user_intention)
        logger.info("• 开始知识库检索（若长时间停在此处，多为 embedding API 慢/无响应）")
        knowledge_list = search_knowledge_base(user_input, history=history, intent=user_intention, top_k=config_module.KNOWLEDGE_TOP_K)
        logger.info("• 知识库内容: %s", knowledge_list)
        knowledge_text = "\n".join([item['content'] for item in knowledge_list]) if knowledge_list else "未找到相关知识内容"
        # 供前端折叠展示：每条含 content, score, chunk_index, chunk_id（均为可序列化类型）
        _emit("knowledge", [{"content": item.get("content", ""), "score": item.get("score"), "chunk_index": item.get("chunk_index"), "chunk_id": item.get("chunk_id")} for item in (knowledge_list or [])])

        # 加载用户个人信息
        user_profile_text = get_profile_text()
        logger.info("• 用户个人信息: %s", user_profile_text)

        current_time = datetime.datetime.now()

        # Fast 模式：仅用知识库+历史+背景一次作答，不调用任何工具
        if mode == "fast":
            logger.info("[Fast] 进入 Fast 模式，单轮作答")
            msg = [
                {"role": "system", "content": fast_prompt.format(
                    user_input=user_input,
                    history=formatted_history,
                    knowledge=knowledge_text,
                    current_time=current_time.strftime("%Y-%m-%d %H:%M:%S"),
                    user_profile=user_profile_text,
                    public_base_url=public_base_url,
                )},
                {"role": "user", "content": user_input},
            ]
            resp = call_openai_fast(msg)
            final_content = (resp.choices[0].message.content or "").strip() if resp and resp.choices else "抱歉，暂时无法回复。"
            rec_questions = get_recommended_questions(
                user_input, final_content, formatted_history, knowledge_text, user_profile_text, mode="fast"
            )
            _emit("recommended_questions", rec_questions)
            execution_time = time.time() - start_time
            log_execution_summary(execution_time, 0, 0, 0, 0, 0)
            return final_content

        # 动态构建子 Agent 信息并注入主提示词；工作区为项目根及全部子目录，不传 work_dir 即从项目根查起
        sub_agents_info = build_sub_agents_info()
        try:
            allowed_workspace_dirs = get_allowed_workspace_hint_text()
        except Exception:
            allowed_workspace_dirs = "项目根及 Web「工具设置」中允许的目录；run_cmd 为通用终端，越界时工具会提示再调整。"

    # 执行前分支：Plan 模式 vs Pro 流程
    if mode == "plan" or use_plan_mode:
        plan_deps = PlanRunnerDeps(
            api_create_with_tools=call_openai_simple_with_tools,
            api_simple=call_openai_simple,
            run_master_iterations=_run_master_iterations,
            extract_json_from_text=extract_json_from_text,
            master_prompt=master_prompt,
            format_history=format_history,
            logger=logger,
            public_base_url=public_base_url,
        )
        # 续传：用户已回复 ask_user，继续同一轮规划/执行
        if plan_pending_ask and plan_user_reply is not None:
            phase = plan_pending_ask.get("phase")
            ctx = plan_pending_ask.get("plan_pending_context") or {}
            if phase == "generate_plan":
                plan, gen_sentinel = generate_plan(
                    ctx.get("user_input", user_input),
                    ctx.get("formatted_history", format_history(history)),
                    ctx.get("knowledge_text", knowledge_text),
                    ctx.get("sub_agents_info", sub_agents_info),
                    plan_deps,
                    plan_ask_reply=plan_user_reply,
                    plan_pending_messages=plan_pending_ask.get("messages"),
                )
                if gen_sentinel:
                    gen_sentinel["plan_pending_context"] = {
                        "user_input": ctx.get("user_input", user_input),
                        "history": ctx.get("history", history),
                        "formatted_history": ctx.get("formatted_history", format_history(history)),
                        "knowledge_text": ctx.get("knowledge_text", knowledge_text),
                        "user_profile_text": ctx.get("user_profile_text", user_profile_text),
                        "sub_agents_info": ctx.get("sub_agents_info", sub_agents_info),
                        "allowed_workspace_dirs": ctx.get("allowed_workspace_dirs", allowed_workspace_dirs),
                    }
                    _q = (gen_sentinel.get("question") or "").strip() or "请补充必要信息以便继续"
                    _emit("plan_ask_user", _q, gen_sentinel)
                    return ""
                if plan:
                    logger.info("[Plan] 续传后进入 Plan 模式执行")
                    plan_ctx = {
                        "user_input": ctx.get("user_input", user_input),
                        "history": ctx.get("history", history),
                        "knowledge_text": ctx.get("knowledge_text", knowledge_text),
                        "user_profile_text": ctx.get("user_profile_text", user_profile_text),
                        "sub_agents_info": ctx.get("sub_agents_info", sub_agents_info),
                        "allowed_workspace_dirs": ctx.get("allowed_workspace_dirs", allowed_workspace_dirs),
                    }
                    final_content, run_sentinel = run_plan_mode(
                        plan, **plan_ctx, deps=plan_deps, on_event=on_event, on_plan_state_update=on_plan_state_update, plan_context=plan_ctx,
                    )
                    if run_sentinel:
                        _q = (run_sentinel.get("question") or "").strip() or "请补充必要信息以便继续"
                        _emit("plan_ask_user", _q, run_sentinel)
                        return ""
                    rec_questions = get_recommended_questions(
                        ctx.get("user_input", user_input), final_content, ctx.get("formatted_history", formatted_history),
                        ctx.get("knowledge_text", knowledge_text), ctx.get("user_profile_text", user_profile_text),
                    )
                    _emit("recommended_questions", rec_questions)
                    log_execution_summary(time.time() - start_time, 0, 0, 0, 0, 0)
                    return final_content
            elif phase == "replan":
                rctx = plan_pending_ask.get("replan_ctx") or {}
                replan_steps, replan_sentinel = replan(
                    rctx.get("goal", ""),
                    rctx.get("completed_steps", []),
                    rctx.get("failed_step_id", ""),
                    rctx.get("failed_step_description", ""),
                    rctx.get("failure_reason", ""),
                    plan_deps,
                    plan_ask_reply=plan_user_reply,
                    plan_pending_messages=plan_pending_ask.get("messages"),
                )
                if replan_sentinel:
                    replan_sentinel["plan"] = plan_pending_ask.get("plan")
                    replan_sentinel["step_index"] = plan_pending_ask.get("step_index")
                    replan_sentinel["plan_pending_context"] = plan_pending_ask.get("plan_pending_context") or {}
                    _q = (replan_sentinel.get("question") or "").strip() or "请补充必要信息以便继续"
                    _emit("plan_ask_user", _q, replan_sentinel)
                    return ""
                if replan_steps:
                    plan = plan_pending_ask.get("plan", {})
                    step_index = plan_pending_ask.get("step_index", 0)
                    steps = plan.get("steps", [])
                    plan["steps"] = steps[:step_index] + replan_steps
                    plan["current_index"] = step_index
                    plan_ctx = plan_pending_ask.get("plan_pending_context") or {}
                    final_content, run_sentinel = run_plan_mode(
                        plan,
                        plan_ctx.get("user_input", user_input),
                        plan_ctx.get("history", history),
                        plan_ctx.get("knowledge_text", knowledge_text),
                        plan_ctx.get("user_profile_text", user_profile_text),
                        plan_ctx.get("sub_agents_info", sub_agents_info),
                        plan_ctx.get("allowed_workspace_dirs", allowed_workspace_dirs),
                        plan_deps,
                        on_event=on_event,
                        on_plan_state_update=on_plan_state_update,
                        initial_step_index=step_index,
                        plan_context=plan_ctx,
                    )
                    if run_sentinel:
                        _q = (run_sentinel.get("question") or "").strip() or "请补充必要信息以便继续"
                        _emit("plan_ask_user", _q, run_sentinel)
                        return ""
                    rec_questions = get_recommended_questions(
                        plan_ctx.get("user_input", user_input), final_content,
                        plan_ctx.get("formatted_history", format_history(plan_ctx.get("history", []))),
                        plan_ctx.get("knowledge_text", knowledge_text),
                        plan_ctx.get("user_profile_text", user_profile_text),
                    )
                    _emit("recommended_questions", rec_questions)
                    log_execution_summary(time.time() - start_time, 0, 0, 0, 0, 0)
                    return final_content
            elif phase == "run_plan_step":
                # 单步执行中 ask_user 续传：将用户回复作为 tool result 继续执行该步，不进入 replan
                plan = plan_pending_ask.get("plan", {})
                step_index = plan_pending_ask.get("step_index", 0)
                plan_ctx = plan_pending_ask.get("plan_pending_context") or {}
                final_content, run_sentinel = run_plan_mode(
                    plan,
                    plan_ctx.get("user_input", user_input),
                    plan_ctx.get("history", history),
                    plan_ctx.get("knowledge_text", knowledge_text),
                    plan_ctx.get("user_profile_text", user_profile_text),
                    plan_ctx.get("sub_agents_info", sub_agents_info),
                    plan_ctx.get("allowed_workspace_dirs", allowed_workspace_dirs),
                    plan_deps,
                    on_event=on_event,
                    on_plan_state_update=on_plan_state_update,
                    initial_step_index=step_index,
                    plan_context=plan_ctx,
                    step_ask_reply=plan_user_reply,
                    step_pending_messages=plan_pending_ask.get("messages"),
                )
                if run_sentinel:
                    _q = (run_sentinel.get("question") or "").strip() or "请补充必要信息以便继续"
                    _emit("plan_ask_user", _q, run_sentinel)
                    return ""
                rec_questions = get_recommended_questions(
                    plan_ctx.get("user_input", user_input), final_content,
                    plan_ctx.get("formatted_history", format_history(plan_ctx.get("history", []))),
                    plan_ctx.get("knowledge_text", knowledge_text),
                    plan_ctx.get("user_profile_text", user_profile_text),
                )
                _emit("recommended_questions", rec_questions)
                log_execution_summary(time.time() - start_time, 0, 0, 0, 0, 0)
                return final_content
            # 续传后仍失败则回退
            logger.info("[Plan] 续传后未得到有效结果，回退到 Pro 模式")

        plan, gen_sentinel = generate_plan(user_input, formatted_history, knowledge_text, sub_agents_info, plan_deps)
        if gen_sentinel:
            gen_sentinel["plan_pending_context"] = {
                "user_input": user_input,
                "history": history,
                "formatted_history": formatted_history,
                "knowledge_text": knowledge_text,
                "user_profile_text": user_profile_text,
                "sub_agents_info": sub_agents_info,
                "allowed_workspace_dirs": allowed_workspace_dirs,
            }
            _q = (gen_sentinel.get("question") or "").strip() or "请补充必要信息以便继续"
            _emit("plan_ask_user", _q, gen_sentinel)
            return ""
        if plan:
            logger.info("[Plan] 进入 Plan 模式执行")
            plan_ctx = {
                "user_input": user_input,
                "history": history,
                "formatted_history": formatted_history,
                "knowledge_text": knowledge_text,
                "user_profile_text": user_profile_text,
                "sub_agents_info": sub_agents_info,
                "allowed_workspace_dirs": allowed_workspace_dirs,
            }
            final_content, run_sentinel = run_plan_mode(
                plan, user_input, history, knowledge_text, user_profile_text,
                sub_agents_info, allowed_workspace_dirs, plan_deps, on_event=on_event,
                on_plan_state_update=on_plan_state_update, plan_context=plan_ctx,
            )
            if run_sentinel:
                _q = (run_sentinel.get("question") or "").strip() or "请补充必要信息以便继续"
                _emit("plan_ask_user", _q, run_sentinel)
                return ""
            rec_questions = get_recommended_questions(
                user_input, final_content, formatted_history, knowledge_text, user_profile_text
            )
            _emit("recommended_questions", rec_questions)
            execution_time = time.time() - start_time
            log_execution_summary(execution_time, 0, 0, 0, 0, 0)
            return final_content
        logger.info("[Plan] 计划生成失败，回退到 Pro 模式")

    message = [
        {"role": "system", "content": master_prompt.format(
            knowledge=knowledge_text,
            user_input=user_input,
            history=formatted_history,
            current_time=current_time.strftime("%Y-%m-%d %H:%M:%S"),
            user_profile=user_profile_text,
            sub_agents_info=sub_agents_info,
            skills_info=get_master_skill_bundle()[2],
            allowed_workspace_dirs=allowed_workspace_dirs,
            public_base_url=public_base_url,
        )},
        {"role": "user", "content": user_input},
    ]

    final_content, _ = _run_master_iterations(message, max_iterations, on_event, user_input, history)
    execution_time = time.time() - start_time
    log_execution_summary(execution_time, max_iterations, 0, 0, 0, 0)
    rec_questions = get_recommended_questions(
        user_input, final_content, formatted_history, knowledge_text, user_profile_text
    )
    _emit("recommended_questions", rec_questions)
    return final_content


def main() -> None:
    """命令行入口：先增量更新技大焦点数据，再循环读入用户问题并调用主代理，结果写入知识库。"""
    logger.info("启动前增量更新技大焦点数据")
    print("正在更新数据库，请稍等")
    run_sztu_news_spider_incremental(start_page=JIAODIAN_START_PAGE)

    index = 1

    while True:
        try:
            query = input("输入问题（输入 'exit' 退出）：")
        except EOFError:
            logger.info("检测到 EOF，程序退出")
            break

        if query.lower() == "exit":
            logger.info("用户请求退出，程序结束")
            break

        if not query.strip():
            continue

        logger.info("• 正在测试 %s: %s", index, query)

        topic_id, _ = resolve_web_session_topic_id(query, CLI_TOPIC_SESSION_ID)
        agent_hist = topic_openai_history(CLI_TOPIC_SESSION_ID, topic_id)
        result = run_master_agent(query, history=agent_hist, max_iterations=8)
        print(result)

        append_user_for_topic(CLI_TOPIC_SESSION_ID, topic_id, query)
        if (result or "").strip():
            append_assistant_for_topic(CLI_TOPIC_SESSION_ID, topic_id, result)

        write_to_knowledge_base(query, result)

        logger.info("• 最终结果:\n%s", result)
        logger.info("==" * 60)
        index += 1


if __name__ == "__main__":
    main()
