# =============================================================================
# Skill 构建子 Agent 入口
# =============================================================================

from sub_agents.skill_constructor.prompt import (
    SUB_AGENT_DESCRIPTION,
    SUB_AGENT_NAME,
    skill_constructor_prompt,
)
from sub_agents.skill_constructor.tools import FUNCTION_REGISTRY, TOOLS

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
                    "description": (
                        "要构建的 Skill 需求：能力说明、交互方式、配置项；可说明是否已有参考文档路径。"
                    ),
                },
            },
            "required": ["task"],
        },
    },
}

skill_constructor = {
    "name": name,
    "description": description,
    "sub_agent_schema": sub_agent_schema,
    "prompt": skill_constructor_prompt,
    "tools": TOOLS,
    "function_registry": FUNCTION_REGISTRY,
}
