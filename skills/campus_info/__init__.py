from skills.campus_info.prompt import campus_info_prompt
from skills.campus_info.tools import TOOLS, FUNCTION_REGISTRY

name = "campus_info"
description = "查询深圳技术大学校园公共信息，包括校内新闻、校园一卡通服务和图书馆藏书。"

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

campus_info = {
    "skill": skill,
    "prompt": campus_info_prompt,
    "tools": TOOLS,
    "function_registry": FUNCTION_REGISTRY,
}
