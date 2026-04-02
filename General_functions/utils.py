# =============================================================================
# 通用工具函数集
# =============================================================================
#
# 本文件包含项目中多处复用的通用函数，集中管理以保持代码简洁。
#
# 函数列表：
#   1. format_history         - 将对话历史列表格式化为可读文本
#   2. extract_json_from_text - 从模型返回的文本中提取 JSON（支持 markdown 代码块）
#   3. build_time_info        - 构建当前时间与学期信息文本
#   4. build_profile_info     - 将用户个人信息构建为注入 prompt 的文本
#   5. log_execution_summary  - 输出一轮执行的统计报告（耗时、Token 等）
#   6. get_project_root       - 项目根目录（含 Run.py、Tool/）
#   7. resolve_and_validate_path - 校验、拼接、存在性检查，存在则返回完整路径
#   8. resolve_project_path   - 仅拼接与项目内校验（写新文件等场景用）
# =============================================================================

import os
import re
import json
import datetime
import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# 6. get_project_root / resolve_and_validate_path / resolve_project_path
# ---------------------------------------------------------------------------

def get_project_root() -> str:
    """项目根目录（包含 Run.py 和 Tool/ 的目录）。"""
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _path_under_root(resolved: str, root: str) -> bool:
    """解析后的路径是否在 root 之下（禁止 .. 逃逸）。"""
    try:
        root_norm = os.path.normpath(root)
        res_norm = os.path.normpath(resolved)
        common = os.path.commonpath([res_norm, root_norm])
        return common == root_norm
    except ValueError:
        return False


def resolve_and_validate_path(path: str, kind: str = "file") -> Optional[str]:
    """
    通用路径入口：接收文件/目录位置，校验在项目内、按项目根拼接、检查存在性；
    存在则返回完整绝对路径，否则返回 None。
    kind: "file" 仅文件, "dir" 仅目录, "any" 文件或目录均可。
    """
    path = (path or "").strip()
    root = get_project_root()
    if not path:
        resolved = root
    elif os.path.isabs(path):
        resolved = os.path.normpath(path)
    else:
        resolved = os.path.normpath(os.path.join(root, path))
    if not _path_under_root(resolved, root):
        return None
    if kind == "file" and not os.path.isfile(resolved):
        return None
    if kind == "dir" and not os.path.isdir(resolved):
        return None
    if kind == "any" and not os.path.exists(resolved):
        return None
    return resolved


def resolve_project_path(path: str) -> Optional[str]:
    """
    仅做拼接与项目内校验，不检查存在性。用于写新文件等场景（目标可不存在）。
    空路径返回项目根；相对路径按项目根拼接；绝对路径须已在项目根之下。
    若解析结果逃出项目根，返回 None（禁止静默回退到根目录，以免写错位置）。
    """
    path = (path or "").strip()
    root = get_project_root()
    if not path:
        return os.path.normpath(root)
    if os.path.isabs(path):
        resolved = os.path.normpath(path)
    else:
        resolved = os.path.normpath(os.path.join(root, path))
    if not _path_under_root(resolved, root):
        return None
    return resolved


# ---------------------------------------------------------------------------
# 1. format_history — 将对话历史列表格式化为可读文本
# ---------------------------------------------------------------------------

# 传入 master_prompt 的对话上下文字符上限，超出部分从最早的消息开始丢弃
HISTORY_CONTEXT_MAX_CHARS = 3000


def format_history(
    history: List[Dict[str, Any]],
    empty_text: str = "无历史对话记录",
    max_chars: Optional[int] = None,
) -> str:
    """
    将 [{"role": "user", "content": "..."}, ...] 格式的对话历史
    转为 "用户: ...\\n助手: ...\\n" 的可读文本。
    若指定 max_chars，则只保留从末尾起不超过该字符数的内容（丢弃最早的消息）。
    """
    if max_chars is None:
        max_chars = HISTORY_CONTEXT_MAX_CHARS
    if not history:
        return empty_text
    # 从末尾向前取消息，使总长度不超过 max_chars
    lines = []
    for i in range(len(history) - 1, -1, -1):
        h = history[i]
        role_name = "用户" if h.get("role") == "user" else "助手"
        line = f"{role_name}: {h.get('content', '')}"
        candidate = "\n".join([line] + lines) if lines else line
        if len(candidate) > max_chars:
            break
        lines.insert(0, line)
    return "\n".join(lines) if lines else empty_text


# ---------------------------------------------------------------------------
# 2. extract_json_from_text — 从模型返回文本中提取 JSON
# ---------------------------------------------------------------------------

def extract_json_from_text(text: str) -> Any:
    """
    从可能包含 ```json ... ``` 包裹的文本中提取并解析 JSON。
    - 优先尝试去除 markdown 代码块后解析
    - 若无代码块则直接解析
    返回解析后的 Python 对象；解析失败抛出 json.JSONDecodeError。
    """
    content = text.strip()
    if "```" in content:
        match = re.search(r"```(?:json)?\s*([\s\S]*?)```", content)
        if match:
            content = match.group(1).strip()
    return json.loads(content)


# ---------------------------------------------------------------------------
# 3. build_time_info — 构建当前时间与学期信息文本
# ---------------------------------------------------------------------------

def build_time_info(user_profile: Optional[Dict[str, str]] = None) -> str:
    """
    根据当前日期计算学年、学期，并结合用户入学年级（如有）限制学期范围。
    返回可直接拼接到 system prompt 末尾的时间信息文本。

    学期划分规则：
      - 9-12月 / 1月 → 第一学期
      - 2-4月        → 第二学期
      - 5-8月        → 第三学期
    """
    now = datetime.datetime.now()
    year, month = now.year, now.month

    info = f"\n\n当前时间信息：\n"
    info += f"当前时间: {now.strftime('%Y-%m-%d %H:%M:%S')}\n"
    info += f"当前年份: {year}\n"
    info += f"当前月份: {month}\n"

    # 计算学年与学期
    if month >= 9 or month <= 1:
        if month >= 9:
            calc_year = f"{year}-{year + 1}"
        else:
            calc_year = f"{year - 1}-{year}"
        calc_sem = "1"
    elif 2 <= month <= 4:
        calc_year = f"{year - 1}-{year}"
        calc_sem = "2"
    else:
        calc_year = f"{year - 1}-{year}"
        calc_sem = "3"

    # 尝试从用户年级提取入学年份，限制学期范围
    enrollment_year = None
    if user_profile and user_profile.get("grade"):
        year_match = re.search(r"(\d{4})", user_profile["grade"].strip())
        if year_match:
            enrollment_year = int(year_match.group(1))

    if enrollment_year:
        last_year = f"{enrollment_year + 3}-{enrollment_year + 4}"
        last_sem = "3"
        info += f"用户入学年份: {enrollment_year}\n"
        info += f"用户可能的学期范围: {enrollment_year}-{enrollment_year + 1}-1 至 {last_year}-{last_sem}\n"

        calc_start = int(calc_year.split("-")[0])
        calc_end = int(calc_year.split("-")[1])

        if calc_start > enrollment_year + 3 or (calc_start == enrollment_year + 3 and calc_end > enrollment_year + 4):
            info += f"当前学期（已限制在用户范围内）: {last_year}-{last_sem}\n"
        elif calc_start < enrollment_year:
            first_year = f"{enrollment_year}-{enrollment_year + 1}"
            info += f"当前学期（已限制在用户范围内）: {first_year}-1\n"
        else:
            info += f"当前学期: {calc_year}-{calc_sem}\n"
    else:
        info += f"当前学期: {calc_year}-{calc_sem}\n"
        info += f"注意: 未获取到用户年级信息，无法限制学期范围\n"

    return info


# ---------------------------------------------------------------------------
# 4. build_profile_info — 将用户个人信息构建为注入 prompt 的文本（含密码）
# ---------------------------------------------------------------------------

def build_profile_info(user_profile: Dict[str, str]) -> str:
    """
    将用户个人信息字典（学号、密码、姓名等）格式化为文本，
    用于拼接到子 Agent 的 system prompt 中。
    """
    lines = ["\n\n用户个人信息："]
    if user_profile.get("student_id"):
        lines.append(f"学号: {user_profile['student_id']}")
    if user_profile.get("password"):
        lines.append(f"密码: {user_profile['password']}")
    if user_profile.get("name"):
        lines.append(f"姓名: {user_profile['name']}")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# 5. log_execution_summary — 输出一轮执行的统计报告
# ---------------------------------------------------------------------------

def log_execution_summary(
    execution_time: float,
    iterations: int,
    api_call_count: int,
    total_prompt_tokens: int,
    total_completion_tokens: int,
    total_tokens: int,
) -> None:
    """将本轮执行的耗时、迭代次数、API 调用次数与 Token 消耗写入日志。"""
    logger.info("==" * 60)
    logger.info("• 执行统计报告:")
    logger.info("• 执行用时: %.2f秒", execution_time)
    logger.info("• 总迭代轮数: %s", iterations)
    logger.info("• API调用次数: %s", api_call_count)
    logger.info("• Token消耗: 输入=%s, 输出=%s, 总计=%s",
                f"{total_prompt_tokens:,}", f"{total_completion_tokens:,}", f"{total_tokens:,}")
    logger.info("==" * 60)
