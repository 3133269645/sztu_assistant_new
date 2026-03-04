# =============================================================================
# 文档助手子 Agent：文档读取、解析与创建的入口与配置
# =============================================================================

from sub_agents.doc_assistant.prompt import doc_assistant_prompt, SUB_AGENT_NAME, SUB_AGENT_DESCRIPTION
from sub_agents.doc_assistant.tools import TOOLS, FUNCTION_REGISTRY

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
                "file_path": {
                    "type": "string",
                    "description": "可选，用户上传的文件绝对路径，当任务涉及读取或处理用户文件时由 Master 传入。",
                },
            },
            "required": ["task"],
        },
    },
}

doc_assistant = {
    "name": name,
    "description": description,
    "sub_agent_schema": sub_agent_schema,
    "prompt": doc_assistant_prompt,
    "tools": TOOLS,
    "function_registry": FUNCTION_REGISTRY,
}
