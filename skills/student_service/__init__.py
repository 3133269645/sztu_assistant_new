from skills.student_service.prompt import student_service_prompt
from skills.student_service.tools import TOOLS, FUNCTION_REGISTRY

name = "student_service"
description = "学生个人教务服务，包括成绩查询等需要登录教务系统的操作。"

skill = {
    "type": "function",
    "function": {
        "name": name,
        "description": description,
        "parameters": {
            "type": "object",
            "properties": {},
            "required": [],
        },
    },
}

student_service = {
    "skill": skill,
    "prompt": student_service_prompt,
    "tools": TOOLS,
    "function_registry": FUNCTION_REGISTRY,
}
