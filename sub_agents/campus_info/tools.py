# =============================================================================
# 校园信息子 Agent 的工具定义与函数注册表
# =============================================================================

from sub_agents.campus_info.scripty_jiaodian import search_jiaodian_news
from sub_agents.campus_info.scripty_school_card import search_school_card_text
from sub_agents.campus_info.search_library import search_library_data

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "search_jiaodian_news",
            "description": "在已离线保存的[技大焦点]新闻标题列表中执行语义检索，返回与查询最相关的标题及相似度。",
            "parameters": {
                "type": "object",
                "properties": {
                    "query_text": {
                        "type": "string",
                        "description": "用户希望检索的话题或关键词，例如 '校运会'、'竞赛获奖'。"
                    },
                    "top_k": {
                        "type": "integer",
                        "description": "返回的相似标题数量，默认 3，最大建议 10。"
                    }
                },
                "required": ["query_text"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "search_school_card_text",
            "description": "在已整理的[校园一卡通]文章标题列表中执行语义检索，以快速定位相关办事指南或通知。",
            "parameters": {
                "type": "object",
                "properties": {
                    "query_text": {
                        "type": "string",
                        "description": "要查询的关键词或问题，例如 '校园卡充值'、'挂失流程'。"
                    },
                    "top_k": {
                        "type": "integer",
                        "description": "返回的匹配数量"
                    }
                },
                "required": ["query_text"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "search_library_data",
            "description": "访问图书馆系统公开接口，获取给定关键词的自动补全建议及主题推荐信息。",
            "parameters": {
                "type": "object",
                "properties": {
                    "keyword": {
                        "type": "string",
                        "description": "要检索的书籍或主题关键词，例如 '人工智能'。"
                    }
                },
                "required": ["keyword"]
            }
        }
    },
]

FUNCTION_REGISTRY = {
    "search_jiaodian_news": search_jiaodian_news,
    "search_school_card_text": search_school_card_text,
    "search_library_data": search_library_data,
}
