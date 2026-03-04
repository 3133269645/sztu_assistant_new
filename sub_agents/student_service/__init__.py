# =============================================================================
# 学生教务子 Agent：成绩、课表等需登录教务系统的个人服务入口与配置
# =============================================================================

from sub_agents.student_service.prompt import student_service_prompt, SUB_AGENT_NAME, SUB_AGENT_DESCRIPTION
from sub_agents.student_service.tools import TOOLS, FUNCTION_REGISTRY

name = SUB_AGENT_NAME
description = SUB_AGENT_DESCRIPTION

sub_agent_schema = {
    "type": "function",
    "function": {
        "name": name,
        "description": description,
        "parameters": {
            "type": "object",
            "properties": {
                "task": {
                    "type": "string",
                    "description": "分配给该子 Agent 的具体任务指令，描述需要完成的操作。",
                },
            },
            "required": ["task"],
        },
    },
}

student_service = {
    "name": name,
    "description": description,
    "sub_agent_schema": sub_agent_schema,
    "prompt": student_service_prompt,
    "tools": TOOLS,
    "function_registry": FUNCTION_REGISTRY,
}
