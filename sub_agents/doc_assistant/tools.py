# =============================================================================
# 文档助手子 Agent 的工具定义与函数注册表
# =============================================================================

from sub_agents.doc_assistant.doc_tools import read_document, write_document, list_documents
from Tool.run_cmd import run_cmd as run_cmd_tool

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "run_cmd",
            "description": "在允许的工作区目录下执行 Shell，查看目录结构、查找文件。【搜索/查找类任务第一步必须先用本工具】用 dir 或 ls（可带 work_dir 如 static/temp_docs）列目录，或用 dir *关键词* /b 按名称搜索。禁止在搜索任务中第一轮只调用 list_documents 而不先调用本工具。",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {
                        "type": "string",
                        "description": "要执行的命令，如 dir、ls、dir /ad /b、dir *实习* /b 等。"
                    },
                    "work_dir": {
                        "type": "string",
                        "description": "可选。工作目录，须在允许列表内（如 static/temp_docs、data），不传则用默认允许目录。"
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
            "description": "列出指定目录下支持格式的文档（txt/csv/docx/md/json），返回文件名、大小、修改时间。【禁止在搜索/查找任务中作为第一轮唯一调用】须先调用 run_cmd 查看目录结构后再用。若本目录无目标，须再 run_cmd 列子目录并对子目录继续 list_documents。",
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
}
