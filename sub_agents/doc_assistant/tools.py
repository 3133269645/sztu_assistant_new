# =============================================================================
# 文档助手子 Agent 的工具定义与函数注册表
# =============================================================================

from sub_agents.doc_assistant.doc_tools import read_document, write_document, list_documents

TOOLS = [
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
            "description": "列出指定目录下所有支持格式的文档文件（txt/csv/docx/md/json），返回文件名、大小和修改时间。",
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
}
