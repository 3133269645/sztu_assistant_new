# =============================================================================
# 主程序入口：智能助手主循环、子 Agent 路由、通用工具调用与知识库写入
# =============================================================================

import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict, List, Optional
import os
from dotenv import load_dotenv
from openai import OpenAI
import datetime
from Config.config import MAX_WORKERS, JIAODIAN_START_PAGE, model_name
from Logs.logs import setup_logging

from Tool.Google_search import google_search
from Tool.image_ocr import analyze_image
from Tool.python_code import execute_python_code
from Tool.run_cmd import run_cmd
from Tool.run_pip import run_pip
from Tool.tools_description import tools_description
from Tool.search_knowledge_base import load_and_index_all, search_knowledge_base
from Tool.content_summarizer import summarize_dialogue
from profile.profile_manager import get_profile_text, get_profile_dict
from sub_agents.campus_info import campus_info
from sub_agents.student_service import student_service
from sub_agents.web_browse import web_browse
from sub_agents.doc_assistant import doc_assistant
from sub_agents.campus_info.scripty_jiaodian import run_sztu_news_spider_incremental
from prompt.Master_prompt import master_prompt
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

logger = setup_logging()
load_dotenv()
client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"), base_url="https://deepseek.akusre.com/v1")

# 启动时预加载知识库索引，供后续检索使用
load_and_index_all()

# 通用工具注册表：主循环中可直接调用的工具（搜索、OCR、执行代码等）
TOOL_FUNCTIONS = {
    "google_search": google_search,
    "analyze_image": analyze_image,
    "execute_python_code": execute_python_code,
    "run_cmd": run_cmd,
    "run_pip": run_pip,
}

# 子 Agent 注册表：按名称路由到对应子 Agent，在独立上下文中执行
sub_agents_map = {
    campus_info["name"]: campus_info,
    student_service["name"]: student_service,
    web_browse["name"]: web_browse,
    doc_assistant["name"]: doc_assistant,
}


def build_sub_agents_info() -> str:
    """从子 Agent 注册表动态生成可用子 Agent 的说明文本，注入到主提示词中。"""
    lines = []
    for idx, (agent_name, agent_config) in enumerate(sub_agents_map.items(), start=1):
        lines.append(f"{idx}. **`{agent_name}`**: {agent_config['description']}")
    return "\n".join(lines)


def call_openai_simple(messages: List[Dict[str, Any]]):
    """仅文本对话的 API 调用，用于意图分类、知识库分类等，不携带 tools。"""
    return client.chat.completions.create(
        model=model_name,
        messages=messages,
    )


def call_openai(messages: List[Dict[str, Any]]):
    """主循环中的 API 调用，携带通用 tools 与子 Agent 入口定义。"""
    return client.chat.completions.create(
        model=model_name,
        messages=messages,
        tools=tools_description,
        tool_choice="auto",
    )


def call_openai_with_tools(messages: List[Dict[str, Any]], tools: List[Dict]):
    """在技能内部调用 API，使用该技能自己的 tools 定义。"""
    response = client.chat.completions.create(
        model=model_name,
        messages=messages,
        tools=tools,
        tool_choice="auto",
    )
    return response.choices[0].message


def get_recommended_questions(
    user_input: str,
    current_reply: str,
    history: str,
    knowledge_text: str,
    user_profile_text: str,
) -> List[str]:
    """
    根据当前用户输入、助手回复、历史、个人信息与检索知识，调用模型生成 3 个推荐追问。
    返回最多 3 个字符串的列表，解析失败或异常时返回空列表。
    """
    logger.info("[问题推荐] 进入 get_recommended_questions, user_input 长度=%s, current_reply 长度=%s",
                len(user_input or ""), len(current_reply or ""))
    try:
        prompt_text = recommended_questions_prompt.format(
            user_input=user_input,
            current_reply=current_reply,
            history=history,
            user_profile=user_profile_text,
            knowledge=knowledge_text,
        )
        logger.info("[问题推荐] 已组装 prompt，长度=%s，开始调用模型", len(prompt_text))
        msg = [
            {"role": "system", "content": "你只输出合法 JSON，不要输出任何其他文字或 markdown 标记。"},
            {"role": "user", "content": prompt_text},
        ]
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
    agent_prompt = agent_config["prompt"]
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
        "content": f"{result_payload}",
    }



def write_to_knowledge_base(user_input: str, assistant_response: str):
    """
    根据用户问题与助手回复，经分类与摘要后写入对应知识库文件（School/Personal/Other）。
    若分类为 None 则跳过写入，返回 False；否则写入并返回 True。
    """
    logger.info("识别结果长度: %s", len(assistant_response))

    try:
        prompt = Knowledge_base_factor_selection_prompt.format(question=user_input, search_content=assistant_response)
        response = client.chat.completions.create(
            model=model_name,
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": user_input},
            ],
        )
    except Exception as e:
        logger.error("知识库分类 API 调用失败: %s", e)
        raise e

    base_name = response.choices[0].message.content.strip()
    logger.info("• 知识库识别结果: %s", base_name)
    if "None" in base_name:
        logger.info("当前内容无需进行记录")
        return False

    # 按分类结果选择知识库文件
    if "School" in base_name:
        file_name = "School.txt"
    elif "Personal" in base_name:
        file_name = "Personal.txt"
    else:
        file_name = "Other.txt"
    logger.info("• 分类结果: %s", base_name)

    logger.info("正在生成知识库摘要...")
    summary = summarize_dialogue(user_input, assistant_response, client, model_name)

    logger.info("• 摘要生成成功")
    logger.info("• 最终写入内容: %s", summary)

    os.makedirs("data/", exist_ok=True)
    final_file_path = os.path.join("data/", file_name)

    with open(final_file_path, "a", encoding="utf-8") as f:
        f.write(f"\n\n{summary}\n-----\n")

    return True


# ---------- 主 Agent 循环 ----------

def run_master_agent(user_input: str, history: List[Dict[str, Any]] = None, max_iterations: int = 10, on_event=None) -> str:
    """
    执行智能助手主循环：先做意图分类与知识库检索，再根据模型选择执行通用工具或路由到技能。
    on_event：可选回调 on_event(event_type, *args)。事件类型含 intent、knowledge、iteration、skill（子 Agent 调度）、skill_tool（子 Agent 工具）、tool。
    """
    def _emit(event_type, *args):
        if on_event:
            try:
                on_event(event_type, *args)
            except Exception:
                pass

    if history is None:
        history = []
    start_time = time.time()
    total_prompt_tokens = 0
    total_completion_tokens = 0
    total_tokens = 0
    api_call_count = 0

    logger.info("• 用户查询: %s", user_input)
    logger.info("==" * 60)

    formatted_history = format_history(history)

    # 调用大模型进行用户意图分类
    message = [
        {"role": "system", "content": user_input_intention_classify.format(
            user_input=user_input,
            history=formatted_history
        )},
        {"role": "user", "content": user_input},
    ]
    intent_resp = call_openai_simple(message)
    user_intention = intent_resp.choices[0].message.content if intent_resp and intent_resp.choices else "Other"
    _emit("intent", user_intention)

    # 根据意图与历史检索知识库，取 top_k 条
    logger.info("• 意图分类: %s", user_intention)
    knowledge_list = search_knowledge_base(user_input, history=history, intent=user_intention, top_k=3)
    logger.info("• 知识库内容: %s", knowledge_list)
    knowledge_text = "\n".join([item['content'] for item in knowledge_list]) if knowledge_list else "未找到相关知识内容"
    _emit("knowledge", len(knowledge_list) if knowledge_list else 0)

    # 加载用户个人信息
    user_profile_text = get_profile_text()
    logger.info("• 用户个人信息: %s", user_profile_text)

    # 动态构建子 Agent 信息并注入主提示词
    sub_agents_info = build_sub_agents_info()
    try:
        from Config.config import ALLOWED_CMD_DIRS
        allowed_workspace_dirs = ", ".join(ALLOWED_CMD_DIRS) if ALLOWED_CMD_DIRS else "（未配置）"
    except Exception:
        allowed_workspace_dirs = "data, static/temp_docs, static/temp_images, captured_content"
    current_time = datetime.datetime.now()
    message = [
        {"role": "system", "content": master_prompt.format(
            knowledge=knowledge_text,
            user_input=user_input,
            history=formatted_history,
            current_time=current_time.strftime("%Y-%m-%d %H:%M:%S"),
            user_profile=user_profile_text,
            sub_agents_info=sub_agents_info,
            allowed_workspace_dirs=allowed_workspace_dirs,
        )},
        {"role": "user", "content": user_input},
    ]

    for iteration in range(1, max_iterations + 1):
        logger.info("• 第 %s 轮迭代:", iteration)
        _emit("iteration", iteration)

        response = call_openai(message)

        # 统计 Token
        api_call_count += 1
        if getattr(response, "usage", None):
            prompt_tokens = response.usage.prompt_tokens
            completion_tokens = response.usage.completion_tokens
            tokens_used = response.usage.total_tokens
            total_prompt_tokens += prompt_tokens
            total_completion_tokens += completion_tokens
            total_tokens += tokens_used
            logger.info("• Token: %s + %s = %s", prompt_tokens, completion_tokens, tokens_used)

        assistant_msg = response.choices[0].message
        conversation = {
            "role": assistant_msg.role,
            "content": assistant_msg.content,
        }
        if assistant_msg.tool_calls:
            conversation["tool_calls"] = assistant_msg.tool_calls

        message.append(conversation)

        tool_calls = assistant_msg.tool_calls or []

        if not tool_calls:
            # 模型未请求工具，将当前回复作为最终答案返回
            final_content = assistant_msg.content or ""
            # 当前对话结束：生成 3 个推荐问题并推送事件，再返回
            logger.info("[问题推荐] 分支1(无 tool_calls)：准备调用 get_recommended_questions")
            rec_questions = get_recommended_questions(
                user_input, final_content, formatted_history, knowledge_text, user_profile_text
            )
            logger.info("[问题推荐] 分支1 得到 rec_questions 数量=%s, 内容=%s", len(rec_questions), rec_questions)
            _emit("recommended_questions", rec_questions)
            logger.info("[问题推荐] 分支1 已 _emit recommended_questions")
            execution_time = time.time() - start_time
            log_execution_summary(
                execution_time, iteration, api_call_count,
                total_prompt_tokens, total_completion_tokens, total_tokens
            )
            return final_content

        logger.info("• 调用请求: %s 个", len(tool_calls))

        # 将 tool_calls 分为：子 Agent 调用 与 仅通用工具调用
        agent_calls = [tc for tc in tool_calls if tc.function.name in sub_agents_map]
        tool_only_calls = [tc for tc in tool_calls if tc.function.name in TOOL_FUNCTIONS]

        # 先处理所有子 Agent 调用，提取 task 指令并注入用户个人信息
        user_profile_dict = get_profile_dict()
        for tc in agent_calls:
            agent_name = tc.function.name
            agent_args = json.loads(tc.function.arguments or "{}")
            agent_task = agent_args.get("task", "")
            agent_file = agent_args.get("file_path", "")
            if agent_file:
                agent_task += f"\n[文件路径: {agent_file}]"
            logger.info("• 路由到子 Agent: %s, task: %s", agent_name, agent_task)
            _emit("skill", agent_name, agent_task)
            result_text = run_sub_agent(agent_name, sub_agents_map[agent_name], user_input, history, on_event=on_event, user_profile=user_profile_dict, task=agent_task)
            message.append({
                "role": "tool",
                "tool_call_id": tc.id,
                "content": result_text,
            })

        # 再并发执行通用工具调用
        if tool_only_calls:
            for tc in tool_only_calls:
                _emit("tool", tc.function.name, json.loads(tc.function.arguments or "{}"))
            max_workers = min(MAX_WORKERS, len(tool_only_calls)) or 1
            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                future_to_tc = {executor.submit(execute_tool_call, tc): tc for tc in tool_only_calls}
                for future in as_completed(future_to_tc):
                    tc = future_to_tc[future]
                    tool_message = future.result()
                    _emit("tool_result", tc.function.name, tool_message.get("content", ""))
                    message.append(tool_message)

    # 已达最大迭代次数，追加一条用户消息要求模型给出最终回答
    logger.info("• 达到最大迭代次数 (%s)，请求最终回答。", max_iterations)
    message.append({"role": "user", "content": "请基于以上工具调用结果，为用户提供准确、完整的回答。"})

    final_response = call_openai(message)

    api_call_count += 1
    if getattr(final_response, "usage", None):
        total_prompt_tokens += final_response.usage.prompt_tokens
        total_completion_tokens += final_response.usage.completion_tokens
        total_tokens += final_response.usage.total_tokens

    execution_time = time.time() - start_time
    log_execution_summary(
        execution_time, max_iterations, api_call_count,
        total_prompt_tokens, total_completion_tokens, total_tokens
    )

    final_content = final_response.choices[0].message.content or ""
    # 当前对话结束：生成 3 个推荐问题并推送事件，再返回
    logger.info("[问题推荐] 分支2(达到最大迭代)：准备调用 get_recommended_questions")
    rec_questions = get_recommended_questions(
        user_input, final_content, formatted_history, knowledge_text, user_profile_text
    )
    logger.info("[问题推荐] 分支2 得到 rec_questions 数量=%s, 内容=%s", len(rec_questions), rec_questions)
    _emit("recommended_questions", rec_questions)
    logger.info("[问题推荐] 分支2 已 _emit recommended_questions")
    return final_content


def main() -> None:
    """命令行入口：先增量更新技大焦点数据，再循环读入用户问题并调用主代理，结果写入知识库。"""
    logger.info("启动前增量更新技大焦点数据")
    print("正在更新数据库，请稍等")
    run_sztu_news_spider_incremental(start_page=JIAODIAN_START_PAGE)

    history: List[Dict[str, Any]] = []
    max_history = 5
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

        history.append({"role": "user", "content": query})

        result = run_master_agent(query, history=history, max_iterations=8)
        print(result)

        history.append({"role": "assistant", "content": result})

        write_to_knowledge_base(query, result)

        while len(history) > max_history:
            history.pop(0)
            history.pop(0)
            logger.debug("历史对话超出 %d 条，已删除最旧的对话对。", max_history)

        logger.info("• 最终结果:\n%s", result)
        logger.info("==" * 60)
        index += 1


if __name__ == "__main__":
    main()
