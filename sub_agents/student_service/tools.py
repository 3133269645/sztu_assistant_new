# =============================================================================
# 学生教务子 Agent 的工具定义与函数注册表
# =============================================================================

from sub_agents.student_service.scripty_jiaowu_system import search_jiaowu_score

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "search_jiaowu_score",
            "description": "通过教务系统登录后抓取成绩页面，解析并返回成绩表数据。需要提供有效的学号和密码。",
            "parameters": {
                "type": "object",
                "properties": {
                    "username": {
                        "type": "string",
                        "description": "教务系统登录账号，通常为学号。"
                    },
                    "password": {
                        "type": "string",
                        "description": "教务系统登录密码。"
                    },
                    "kksj": {
                        "type": "string",
                        "description": "可选参数，指定查询的学期。格式为：YYYY-YYYY-N（例如：2023-2024-1 表示2023-2024学年第一学期，2023-2024-2 表示第二学期，2023-2024-3 表示第三学期）。如果为空字符串或不提供，则查询所有学期的成绩。每年有3个学期。"
                    }
                },
                "required": ["username", "password"]
            }
        }
    },
]

FUNCTION_REGISTRY = {
    "search_jiaowu_score": search_jiaowu_score,
}
