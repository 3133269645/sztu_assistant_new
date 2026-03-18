# =============================================================================
# Plan/Replan 阶段可用工具描述：仅 ask_user，供制定计划前或 replan 时向用户发起必要补充询问
# =============================================================================

from typing import Any, Dict, List


def plan_constructor_tools() -> List[Dict[str, Any]]:
    """返回 Plan/Replan 阶段可用的工具列表（仅 ask_user）。"""
    return [
        {
            "type": "function",
            "function": {
                "name": "ask_user",
                "description": (
                    "当且仅当必须用户补充信息才能继续规划或重规划时调用。"
                    "向用户发起一次询问，获取回复后在同一轮思考链路中继续，不开启新对话。"
                    "非必要不调用；仅在信息缺失会导致计划无法制定或步骤无法执行时使用。"
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "question": {
                            "type": "string",
                            "description": "向用户展示的询问内容，应具体说明需要补充的信息（例如：请说明要查找的文件名或大致路径、请确认要使用的日期等）。",
                        }
                    },
                    "required": ["question"],
                },
            },
        },
    ]


# 兼容：以 list 形式导出，便于 Run 直接使用
plan_constructor_tools_description = plan_constructor_tools
