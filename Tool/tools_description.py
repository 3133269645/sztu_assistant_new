# =============================================================================
# 主模型可见的工具列表：3 个通用工具（搜索、识图、执行代码）+ 各子 Agent 入口
# =============================================================================

from sub_agents.campus_info import campus_info
from sub_agents.student_service import student_service
from sub_agents.doc_assistant import doc_assistant
from sub_agents.diagram_agent import diagram_agent
from sub_agents.skill_constructor import skill_constructor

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
            "description": "获取项目根下仅文件夹的树（Markdown），不含文件名。需要鸟瞰目录结构时调用；之后如何用 run_cmd 下钻由你自行决定。产出文件时在回复中写相对项目根的完整正确路径。",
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
            "description": "在本项目允许的目录下执行 Shell，相当于你的一双「终端手」：列目录、创建/编辑/移动/复制文件、管道与重定向、运行脚本、查看运行环境（如 python -c、pip list、conda env list 等）——按需自行组合；**不**需要在脑内先过一遍「权限清单」：只有**涉及文件路径**时，相对路径会落在当前工作目录下；若命令与读写文件无关，照常执行即可。若服务端配置了允许目录，越界时工具会报错，再换 work_dir 或请用户调整「工具设置」。查找文件时优先分层进入子目录，避免一次性全盘递归导致超时。",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {
                        "type": "string",
                        "description": "要执行的一条或一组命令（可用 && 串联）。按任务自选：如 dir/ls、mkdir、type/cat、copy/move、pip、conda、python 等。"
                    },
                    "work_dir": {
                        "type": "string",
                        "description": "可选。相对项目根的工作目录；命令在**该目录**下执行（cwd）。需要把生成物落在某子目录、或命令里使用相对路径时指定；不传则使用默认允许根。"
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
    doc_assistant["sub_agent_schema"],
    diagram_agent["sub_agent_schema"],
    skill_constructor["sub_agent_schema"],
]

tools_description = general_tools + sub_agent_schemas
