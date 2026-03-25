# =============================================================================
# 画图子 Agent：思维导图等图表生成的入口与配置（后续可扩展其它画图功能）
# =============================================================================

from sub_agents.diagram_agent.prompt import (
    diagram_agent_prompt,
    SUB_AGENT_NAME,
    SUB_AGENT_DESCRIPTION,
)
from sub_agents.diagram_agent.tools import TOOLS, FUNCTION_REGISTRY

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
                        "仅描述「要画成思维导图」的内容，不要用本工具做搜索/读文件/写文档。"
                        "建议结构：①中心主题（一句话）；②用户希望画进导图的分支——章节名、关键词、大纲、原文要点可直接整段粘贴。"
                        "示例：「中心主题：计算机网络复习；分支：物理层、数据链路层、网络层（含 IP、路由）、传输层（TCP/UDP）、应用层（HTTP/DNS）」。"
                    ),
                },
            },
            "required": ["task"],
        },
    },
}

diagram_agent = {
    "name": name,
    "description": description,
    "sub_agent_schema": sub_agent_schema,
    "prompt": diagram_agent_prompt,
    "tools": TOOLS,
    "function_registry": FUNCTION_REGISTRY,
}
