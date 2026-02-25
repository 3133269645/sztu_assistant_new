from skills.web_browse.prompt import web_browse_prompt
from skills.web_browse.tools import TOOLS, FUNCTION_REGISTRY

name = "web_browse"
description = "启动浏览器访问网页并提取内容，适用于需要打开链接、交互操作或截图分析的场景。"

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

web_browse = {
    "skill": skill,
    "prompt": web_browse_prompt,
    "tools": TOOLS,
    "function_registry": FUNCTION_REGISTRY,
}
