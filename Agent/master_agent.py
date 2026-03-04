# =============================================================================
# Master Agent 早期原型：工具 schema 示例，当前未在主流程中使用，供扩展参考
# =============================================================================

# Google 搜索工具的 schema 定义
google_search_tool_schema = {
    "type": "function",
    "function": {
        "name": "google_search",
        "description": "用于获取实时信息或最新事件的工具，可以查询关于学校的信息，网络实时新闻等。输入是需要查询的内容。",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "希望搜索的精确关键词或短语，例如：'今天的天气' 或 '2024年巴黎奥运会金牌榜'。",
                }
            },
            "required": ["query"],
        },
    }
}

# 工具列表（当前仅含 google_search）
tools_schema = [
    google_search_tool_schema,
]

tools = []