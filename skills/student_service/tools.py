from skills.student_service.scripty_jiaowu_system import search_jiaowu_score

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
