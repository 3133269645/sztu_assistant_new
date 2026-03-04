# =============================================================================
# 网页浏览子 Agent 的工具定义与函数注册表
# =============================================================================

from sub_agents.web_browse.browser_agent import run_browser_agent
from Tool.image_ocr import analyze_image

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "run_browser_agent",
            "description": "启动浏览器访问指定网页，执行点击、输入、滚动等操作，并提取页面信息（截图或文本）。适用于需要交互才能获取数据的场景。",
            "parameters": {
                "type": "object",
                "properties": {
                    "goal": {
                        "type": "string",
                        "description": "清晰的任务目标描述，例如 '在深圳技术大学官网搜索校历并截图'。"
                    },
                    "url": {
                        "type": "string",
                        "description": "任务开始时的初始 URL，例如 'https://www.sztu.edu.cn/'。"
                    }
                },
                "required": ["goal", "url"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "analyze_image",
            "description": "识别图片内容并生成描述，用于分析 run_browser_agent 返回的网页截图。",
            "parameters": {
                "type": "object",
                "properties": {
                    "image_input": {
                        "type": "string",
                        "description": "图片本地路径、网络 URL 或 data URL。"
                    },
                    "prompt": {
                        "type": "string",
                        "description": "可选，自定义提问。"
                    }
                },
                "required": ["image_input"]
            }
        }
    },
]

FUNCTION_REGISTRY = {
    "run_browser_agent": run_browser_agent,
    "analyze_image": analyze_image,
}
