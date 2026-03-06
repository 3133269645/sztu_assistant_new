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
                    "description": "仅限文档内容相关：在给定路径上读取/创建/列出文档。须包含具体文件路径（由 Master 先通过 run_cmd 建好目录后提供）。禁止包含“创建文件夹”“移动到桌面”等超出本 Agent 能力的指令。",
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
