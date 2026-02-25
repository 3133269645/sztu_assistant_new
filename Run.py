
import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict, List
import os
from dotenv import load_dotenv
from openai import OpenAI
import datetime
from Config.config import MAX_WORKERS, JIAODIAN_START_PAGE, model_name
from Logs.logs import setup_logging

# --- 通用工具 ---
from Tool.Google_search import google_search
from Tool.image_ocr import analyze_image
from Tool.python_code import execute_python_code
from Tool.tools_description import tools_description
from Tool.search_knowledge_base import load_and_index_all, search_knowledge_base
from Tool.content_summarizer import summarize_dialogue

# --- Skills ---
from skills.campus_info import campus_info
from skills.student_service import student_service
from skills.web_browse import web_browse

# --- 爬虫（启动时增量更新用） ---
from skills.campus_info.scripty_jiaodian import run_sztu_news_spider_incremental

# --- Prompts ---
from prompt.Master_prompt import master_prompt
from prompt.user_input_intention_classify import user_input_intention_classify
from prompt.Knowledge_base_factor_selection_prompt import Knowledge_base_factor_selection_prompt

logger = setup_logging()

load_dotenv()

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"), base_url="https://deepseek.akusre.com/v1")

# 预加载知识库索引
load_and_index_all()

# --- 通用工具注册表（外层直接执行） ---
TOOL_FUNCTIONS = {
    "google_search": google_search,
    "analyze_image": analyze_image,
    "execute_python_code": execute_python_code,
}

# --- Skills 注册表（路由到独立子对话） ---
skills_map = {
    campus_info["skill"]["function"]["name"]: campus_info,
    student_service["skill"]["function"]["name"]: student_service,
    web_browse["skill"]["function"]["name"]: web_browse,
}


def call_openai_simple(messages: List[Dict[str, Any]]):
    """纯文本调用（意图分类、知识库分类等，不带 tools）"""
    return client.chat.completions.create(
        model=model_name,
        messages=messages,
    )


def call_openai(messages: List[Dict[str, Any]]):
    """外层主循环调用（带 tools + skills）"""
    return client.chat.completions.create(
        model=model_name,
        messages=messages,
        tools=tools_description,
        tool_choice="auto",
    )


def call_openai_with_tools(messages: List[Dict[str, Any]], tools: List[Dict]):
    """Skill 内层调用，使用 skill 自己的 tools"""
    response = client.chat.completions.create(
        model=model_name,
        messages=messages,
        tools=tools,
        tool_choice="auto",
    )
    return response.choices[0].message


# --- Skill 执行器 ---

def run_skill(skill_name: str, skill_config: dict, user_message: str, history: List[Dict[str, Any]]) -> str:
    """在独立上下文中执行一个 skill，循环处理 tool_calls 直到返回纯文本。"""
    print(f"\n>>> SKILL 启动: {skill_name}")
    print(f"    用户原始输入: {user_message}")
    print(f"    携带历史对话: {len(history)} 条")

    msgs = [
        {"role": "system", "content": skill_config["prompt"]},
        *history,
        {"role": "user", "content": user_message},
    ]

    round_num = 0
    assistant_msg = call_openai_with_tools(msgs, skill_config["tools"])
    msgs.append(assistant_msg)
    round_num += 1

    if assistant_msg.tool_calls:
        print(f"    第{round_num}轮 → 模型请求调用工具:")
        for tc in assistant_msg.tool_calls:
            print(f"      - {tc.function.name}({tc.function.arguments})")
    else:
        print(f"    第{round_num}轮 → 模型直接回复: {assistant_msg.content}")

    while assistant_msg.tool_calls:
        for tool_call in assistant_msg.tool_calls:
            tool_name = tool_call.function.name
            tool_args = json.loads(tool_call.function.arguments)
            print(f"    执行工具: {tool_name}, 参数: {json.dumps(tool_args, ensure_ascii=False)}")

            result = skill_config["function_registry"][tool_name](**tool_args)
            result_str = json.dumps(result, ensure_ascii=False)
            print(f"    工具返回: {result_str}")

            msgs.append({
                "role": "tool",
                "tool_call_id": tool_call.id,
                "content": result_str,
            })

        assistant_msg = call_openai_with_tools(msgs, skill_config["tools"])
        msgs.append(assistant_msg)
        round_num += 1

        if assistant_msg.tool_calls:
            print(f"    第{round_num}轮 → 模型继续调用工具:")
            for tc in assistant_msg.tool_calls:
                print(f"      - {tc.function.name}({tc.function.arguments})")
        else:
            print(f"    第{round_num}轮 → 模型最终回复: {assistant_msg.content}")

    print(f"<<< SKILL 结束: {skill_name}, 共 {round_num} 轮\n")
    return assistant_msg.content


# --- 通用工具执行 ---

def execute_tool_call(tool_call) -> Dict[str, Any]:
    """执行单个通用工具调用"""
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


def _log_execution_summary(
    execution_time: float,
    iterations: int,
    api_call_count: int,
    total_prompt_tokens: int,
    total_completion_tokens: int,
    total_tokens: int,
) -> None:
    logger.info("==" * 60)
    logger.info("• 执行统计报告:")
    logger.info("• 执行用时: %.2f秒", execution_time)
    logger.info("• 总迭代轮数: %s", iterations)
    logger.info("• API调用次数: %s", api_call_count)
    logger.info("• Token消耗: 输入=%s, 输出=%s, 总计=%s",
                f"{total_prompt_tokens:,}", f"{total_completion_tokens:,}", f"{total_tokens:,}")
    logger.info("==" * 60)


def write_to_knowledge_base(user_input: str, assistant_response: str):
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


# --- 主 Agent 循环 ---

def run_master_agent(user_input: str, history: List[Dict[str, Any]] = None, max_iterations: int = 10) -> str:
    """执行智能助手主循环：支持通用 tool 直接执行 + skill 路由两条分支。"""
    if history is None:
        history = []
    start_time = time.time()
    total_prompt_tokens = 0
    total_completion_tokens = 0
    total_tokens = 0
    api_call_count = 0

    logger.info("• 用户查询: %s", user_input)
    logger.info("==" * 60)

    # 格式化历史记录
    formatted_history = ""
    if history:
        for h in history:
            role_name = "用户" if h['role'] == 'user' else "助手"
            formatted_history += f"{role_name}: {h['content']}\n"
    else:
        formatted_history = "无历史对话记录"

    # 意图分类（保留）
    message = [
        {"role": "system", "content": user_input_intention_classify.format(
            user_input=user_input,
            history=formatted_history
        )},
        {"role": "user", "content": user_input},
    ]
    intent_resp = call_openai_simple(message)
    user_intention = intent_resp.choices[0].message.content if intent_resp and intent_resp.choices else "Other"

    # 检索知识库（保留）
    logger.info("• 意图分类: %s", user_intention)
    knowledge_list = search_knowledge_base(user_input, history=history, intent=user_intention, top_k=3)
    logger.info("• 知识库内容: %s", knowledge_list)
    knowledge_text = "\n".join([item['content'] for item in knowledge_list]) if knowledge_list else "未找到相关知识内容"

    # 构建初始 Prompt
    current_time = datetime.datetime.now()
    message = [
        {"role": "system", "content": master_prompt.format(
            knowledge=knowledge_text,
            user_input=user_input,
            history=formatted_history,
            current_time=current_time.strftime("%Y-%m-%d %H:%M:%S")
        )},
        {"role": "user", "content": user_input},
    ]

    for iteration in range(1, max_iterations + 1):
        logger.info("• 第 %s 轮迭代:", iteration)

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
            # 无 tool_calls，返回最终文本
            final_content = assistant_msg.content or ""
            execution_time = time.time() - start_time
            _log_execution_summary(
                execution_time, iteration, api_call_count,
                total_prompt_tokens, total_completion_tokens, total_tokens
            )
            return final_content

        logger.info("• 调用请求: %s 个", len(tool_calls))

        # 分类处理：skill 路由 vs 通用 tool 执行
        skill_calls = [tc for tc in tool_calls if tc.function.name in skills_map]
        tool_only_calls = [tc for tc in tool_calls if tc.function.name in TOOL_FUNCTIONS]

        # 1. 执行 skill 调用
        for tc in skill_calls:
            skill_name = tc.function.name
            logger.info("• 路由到 Skill: %s", skill_name)
            result_text = run_skill(skill_name, skills_map[skill_name], user_input, history)
            message.append({
                "role": "tool",
                "tool_call_id": tc.id,
                "content": result_text,
            })

        # 2. 并发执行通用 tool
        if tool_only_calls:
            max_workers = min(MAX_WORKERS, len(tool_only_calls)) or 1
            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                futures = [executor.submit(execute_tool_call, tc) for tc in tool_only_calls]
                for future in as_completed(futures):
                    tool_message = future.result()
                    message.append(tool_message)

    # 达到最大迭代
    logger.info("• 达到最大迭代次数 (%s)，请求最终回答。", max_iterations)
    message.append({"role": "user", "content": "请基于以上工具调用结果，为用户提供准确、完整的回答。"})

    final_response = call_openai(message)

    api_call_count += 1
    if getattr(final_response, "usage", None):
        total_prompt_tokens += final_response.usage.prompt_tokens
        total_completion_tokens += final_response.usage.completion_tokens
        total_tokens += final_response.usage.total_tokens

    execution_time = time.time() - start_time
    _log_execution_summary(
        execution_time, max_iterations, api_call_count,
        total_prompt_tokens, total_completion_tokens, total_tokens
    )

    return final_response.choices[0].message.content or ""


def main() -> None:
    """命令行入口：循环读取用户问题并调用主代理。"""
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
