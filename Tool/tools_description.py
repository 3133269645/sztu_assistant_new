# =============================================================================
# 主模型可见的工具列表：3 个通用工具（搜索、识图、执行代码）+ 各子 Agent 入口
# =============================================================================

from sub_agents.campus_info import campus_info
from sub_agents.student_service import student_service
from sub_agents.web_browse import web_browse
from sub_agents.doc_assistant import doc_assistant
from sub_agents.diagram_agent import diagram_agent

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
    {
        "type": "function",
        "function": {
            "name": "get_workspace_folder_tree",
            "description": "获取工作区目录树（仅文件夹、不含具体文件名），动态返回。找具体文件时：先调本工具根据树和文件名/类型定位可能目录 → 再进入这些目录用 run_cmd/list_documents 查看该层具体文件并判断。成功找到文件后，回复或步骤结果中须写明完整路径（如 web/static/temp_docs/日记模板.docx），勿只写「已找到《xx》」。",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "run_cmd",
            "description": "在允许的工作区目录下执行 Shell（权限仅限当前工作目录）：列目录(dir/ls)、建文件夹(mkdir)、读写/编辑文件(type/cat、echo >、copy/move 等）。查找文件时建议先调用 get_workspace_folder_tree 获取目录树，再用本工具对具体目录操作；对列出的每一个子文件夹都必须单独指定 work_dir 再查，不得跳过任何子目录。禁止使用 dir /s 或一次命令带多个文件名。work_dir 不传即项目根。",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {
                        "type": "string",
                        "description": "要执行的命令。查找时用 ls 或 dir /b 列当前目录；对每一个子文件夹都必须单独指定 work_dir 再查，不得跳过任一子目录。禁止 dir /s 或一次带多个文件名。"
                    },
                    "work_dir": {
                        "type": "string",
                        "description": "可选。工作目录，为项目根下的子目录（如 data、web、static/temp_docs）；不传则使用项目根目录，可查整个 sztu_new 下所有文件与文件夹。"
                    },
                    "timeout_seconds": {
                        "type": "integer",
                        "description": "可选。命令超时时间（秒），默认 30。"
                    }
                },
                "required": ["command"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "run_pip",
            "description": "在当前 Python 环境中执行 pip install 或 pip list，会真实影响运行环境。当子 Agent 或 execute_python_code 报错缺少某模块（如 ModuleNotFoundError）时，可用此工具安装依赖后重试。",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "description": "install 或 list。install 表示安装包，list 表示列出已安装包。"
                    },
                    "package": {
                        "type": "string",
                        "description": "要安装的包名，如 requests、numpy。action 为 install 时必填（若未填 requirement_file）。"
                    },
                    "requirement_file": {
                        "type": "string",
                        "description": "可选。requirements.txt 路径，用于 pip install -r。"
                    },
                    "timeout_seconds": {
                        "type": "integer",
                        "description": "可选。超时时间（秒），默认 120。"
                    }
                },
                "required": ["action"]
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
    diagram_agent["sub_agent_schema"],
]

tools_description = general_tools + sub_agent_schemas
