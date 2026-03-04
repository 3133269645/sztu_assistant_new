# =============================================================================
# 主模型可见的工具列表：3 个通用工具（搜索、识图、执行代码）+ 各子 Agent 入口
# =============================================================================

from sub_agents.campus_info import campus_info
from sub_agents.student_service import student_service
from sub_agents.web_browse import web_browse
from sub_agents.doc_assistant import doc_assistant

# 通用工具的函数 schema，供主循环调用
general_tools = [
    {
        "type": "function",
        "function": {
            "name": "google_search",
            "description": "使用 Google 自定义搜索检索公开网页，获取校外资讯、背景知识、新闻等信息。",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "需要检索的关键词或问题，例如 '深圳技术大学招生简章'。"
                    },
                    "num_results": {
                        "type": "integer",
                        "description": "期望返回的搜索结果数量（最大 10，默认 5）。"
                    }
                },
                "required": ["query"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "analyze_image",
            "description": "识别图片内容并生成精简且关键信息完整的描述，支持本地路径、图片 URL 或 data URL。",
            "parameters": {
                "type": "object",
                "properties": {
                    "image_input": {
                        "type": "string",
                        "description": "图片本地路径、网络 URL 或 data URL。"
                    },
                    "prompt": {
                        "type": "string",
                        "description": "可选，自定义提问，用户没有要求就不填写。"
                    }
                },
                "required": ["image_input"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "execute_python_code",
            "description": "执行 Python 代码并返回运行结果。支持数据处理、数学计算或简单的逻辑运行。",
            "parameters": {
                "type": "object",
                "properties": {
                    "code_input": {
                        "type": "string",
                        "description": "要执行的 Python 代码字符串，或者是包含 Python 代码的本地文件路径。"
                    },
                    "force_run": {
                        "type": "boolean",
                        "description": "是否强制执行代码（当系统提示高风险时）。默认为 False。"
                    }
                },
                "required": ["code_input"]
            }
        }
    },
]

# 子 Agent 入口的极简 schema（仅 name + description）
sub_agent_schemas = [
    campus_info["sub_agent_schema"],
    student_service["sub_agent_schema"],
    web_browse["sub_agent_schema"],
    doc_assistant["sub_agent_schema"],
]

tools_description = general_tools + sub_agent_schemas
