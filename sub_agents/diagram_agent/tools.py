# =============================================================================
# 画图子 Agent 的工具定义与函数注册表（当前仅：画思维导图）
# =============================================================================

from sub_agents.diagram_agent.diagram_tools import draw_mindmap

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "draw_mindmap",
            "description": (
                "生成 Mermaid mindmap 思维导图；返回 mermaid 源码、PNG（image_url，2x 栅格便于预览）、"
                "SVG 矢量（svg_url，放大不糊，网页展示优先用 ![](svg_url)）、必须先调用本工具再回复用户；"
                "topic 为中央节点标题，description 放所有要展开的分支/章节/关键词。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "topic": {
                        "type": "string",
                        "description": "导图正中心的主题，宜短（如「深度学习入门」「第3章复习」）。",
                    },
                    "description": {
                        "type": "string",
                        "description": "可选但推荐。Master 或用户给出的分支列表、章节、要点、关键词；内容越多导图越贴合预期。可整段粘贴未删减。",
                    },
                },
                "required": ["topic"],
            },
        }
    },
]

FUNCTION_REGISTRY = {
    "draw_mindmap": draw_mindmap,
}
