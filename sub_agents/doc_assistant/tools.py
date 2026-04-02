# =============================================================================
# 文档助手子 Agent 的工具定义与函数注册表
# =============================================================================

from sub_agents.doc_assistant.doc_tools import read_document, write_document, list_documents
from Tool.run_cmd import run_cmd as run_cmd_tool, get_workspace_folder_tree

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_workspace_folder_tree",
            "description": "获取工作区目录树（仅文件夹、不含具体文件名），动态返回。找具体文件时：先调本工具定位可能目录 → 再进入这些目录用 run_cmd/list_documents 看该层具体文件并判断。成功找到文件后，回复中须写明完整路径（如 web/static/temp_docs/日记模板.docx），勿只写「已找到《xx》」。",
            "parameters": {"type": "object", "properties": {}, "required": []}
        }
    },
    {
        "type": "function",
        "function": {
            "name": "run_cmd",
            "description": "在允许的工作区目录下执行 Shell：列目录、查找文件、环境检查（pip/conda/python 等）均可。查找文件时建议分层 ls/dir 进入子目录；全盘递归易超时，按需使用。",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {
                        "type": "string",
                        "description": "要执行的命令；查找文件时可 ls、dir /b 等，按目录逐步下钻。"
                    },
                    "work_dir": {
                        "type": "string",
                        "description": "可选。相对项目根的工作目录；不传则从默认允许根执行。"
                    },
                    "timeout_seconds": {
                        "type": "integer",
                        "description": "可选。超时秒数，默认 30。"
                    }
                },
                "required": ["command"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "read_document",
            "description": "读取并解析指定路径的文档文件，将内容以 Markdown 格式返回。支持 txt/csv/docx/md/json。",
            "parameters": {
                "type": "object",
                "properties": {
                    "file_path": {
                        "type": "string",
                        "description": "要读取的文件绝对路径或相对路径，例如 'data/report.docx'。"
                    }
                },
                "required": ["file_path"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "write_document",
            "description": "在指定路径创建或覆写文档文件。支持 txt/csv/docx/md/json。目录不存在时自动创建。",
            "parameters": {
                "type": "object",
                "properties": {
                    "file_path": {
                        "type": "string",
                        "description": "要写入的文件路径，例如 'output/summary.md'。"
                    },
                    "content": {
                        "type": "string",
                        "description": "要写入文件的完整内容文本。对于 docx，支持使用 # 标记标题层级。"
                    },
                    "file_type": {
                        "type": "string",
                        "description": "可选，显式指定文件格式（txt/csv/docx/md/json），不提供时从文件后缀自动推断。"
                    }
                },
                "required": ["file_path", "content"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "list_documents",
            "description": "列出指定目录下支持格式的文档（txt/csv/docx/md/json），返回文件名、大小、修改时间。查找文件时建议配合 run_cmd / get_workspace_folder_tree 先了解目录，再逐层调用本工具；若本目录无目标，继续进入子目录查找。",
            "parameters": {
                "type": "object",
                "properties": {
                    "directory": {
                        "type": "string",
                        "description": "要扫描的目录路径，默认为当前目录。"
                    }
                },
                "required": []
            }
        }
    },
]

FUNCTION_REGISTRY = {
    "read_document": read_document,
    "write_document": write_document,
    "list_documents": list_documents,
    "run_cmd": run_cmd_tool,
    "get_workspace_folder_tree": get_workspace_folder_tree,
}
