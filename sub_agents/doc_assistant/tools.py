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
            "description": "在允许的工作区目录下执行 Shell，查看目录结构、查找文件。【搜索第一步必须先用本工具】查找时先用 ls 或 dir /b 看当前目录；对当前目录下的每一个子文件夹都必须单独进入再 ls/dir /b 或 list_documents，不得跳过任何子文件夹。禁止使用 dir /s 或一次命令带多个文件名。",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {
                        "type": "string",
                        "description": "要执行的命令。查找时用 ls 或 dir /b 列当前目录；对列出的每一个子文件夹都必须单独指定 work_dir 再查，不得跳过任一子目录。禁止 dir /s 或一次带多个文件名。"
                    },
                    "work_dir": {
                        "type": "string",
                        "description": "可选。工作目录，为项目根下的子目录（如 data、static/temp_docs）；不传则从项目根查起，可查整个项目下所有文件与文件夹。"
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
            "description": "列出指定目录下支持格式的文档（txt/csv/docx/md/json），返回文件名、大小、修改时间。【禁止在搜索/查找任务中作为第一轮唯一调用】须先 run_cmd 看目录结构；若本目录无目标，须 run_cmd 列子目录并对列出的每一个子目录逐个调用 list_documents，不得跳过任何子文件夹。",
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
