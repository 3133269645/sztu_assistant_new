# =============================================================================
# Plan/Replan 专用：向用户发起一次必要补充询问，在同一轮思考链路中获取回复后继续
# =============================================================================
# 使用场景：制定计划前或 replan 时，仅当必须用户补充信息才能继续时调用；非必要不询问。
# 调用后当前链路会暂停并等待用户输入，输入后由模型继续规划/重规划，不重新开启新对话轮次。
# =============================================================================

from typing import Any, Dict, List, Optional


# 当模型调用 ask_user 且尚无用户回复时，由执行方返回此标记，便于 Run 层暂停并向前端发起询问
def need_user_input_sentinel(question: str, messages: List[Dict[str, Any]], extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """构造「需要用户输入」的返回结构，供 generate_plan / replan 返回给 Run.py。"""
    out: Dict[str, Any] = {
        "need_user_input": True,
        "question": question,
        "messages": messages,
    }
    if extra:
        out.update(extra)
    return out


def execute_ask_user(question: str, user_reply: Optional[str]) -> str:
    """
    执行 ask_user 工具：若有用户回复（续传场景）则直接返回该回复作为 tool result；
    否则由调用方检测后返回 need_user_input_sentinel，暂停链路并向前端发起询问。
    """
    if user_reply is not None and user_reply.strip():
        return user_reply.strip()
    # 无回复时由上层根据 tool_calls 构造 need_user_input_sentinel，此处仅占位返回
    return ""
