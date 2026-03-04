# =============================================================================
# 校园信息子 Agent：校内新闻、一卡通、图书馆等公共信息查询的入口与配置
# =============================================================================

from sub_agents.campus_info.prompt import campus_info_prompt, SUB_AGENT_NAME, SUB_AGENT_DESCRIPTION
from sub_agents.campus_info.tools import TOOLS, FUNCTION_REGISTRY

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

campus_info = {
    "name": name,
    "description": description,
    "sub_agent_schema": sub_agent_schema,
    "prompt": campus_info_prompt,
    "tools": TOOLS,
    "function_registry": FUNCTION_REGISTRY,
}
