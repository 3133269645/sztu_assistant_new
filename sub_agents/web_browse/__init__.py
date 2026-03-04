# =============================================================================
# 网页浏览子 Agent：打开链接、页面操作与内容提取的入口与配置
# =============================================================================

from sub_agents.web_browse.prompt import web_browse_prompt, SUB_AGENT_NAME, SUB_AGENT_DESCRIPTION
from sub_agents.web_browse.tools import TOOLS, FUNCTION_REGISTRY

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

web_browse = {
    "name": name,
    "description": description,
    "sub_agent_schema": sub_agent_schema,
    "prompt": web_browse_prompt,
    "tools": TOOLS,
    "function_registry": FUNCTION_REGISTRY,
}
