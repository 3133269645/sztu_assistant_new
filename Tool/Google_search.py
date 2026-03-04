# =============================================================================
# Google 自定义搜索：通过 Custom Search JSON API 执行网络搜索
# =============================================================================

import os
from typing import Dict, List

from dotenv import load_dotenv
from googleapiclient.discovery import build

from Logs.logs import setup_logging

load_dotenv()
API_KEY = os.getenv("GOOGLE_API_KEY")
CSE_ID = os.getenv("GOOGLE_CSE_ID")
logger = setup_logging()


def google_search(query: str, num_results: int = 5) -> List[Dict]:
    """
    使用 Google Custom Search JSON API 执行网络搜索，返回标题、链接与摘要。
    需在 .env 中配置 GOOGLE_API_KEY 与 GOOGLE_CSE_ID。
    """
    if not API_KEY or not CSE_ID:
        logger.error("环境变量未设置: GOOGLE_API_KEY 或 GOOGLE_CSE_ID")
        return []

    logger.info("Google Search: %s (limit %s)", query, num_results)
    try:
        service = build("customsearch", "v1", developerKey=API_KEY)
        result = service.cse().list(q=query, cx=CSE_ID, num=min(num_results, 10)).execute()
        search_items = result.get('items', [])

        formatted_results = []
        for item in search_items:
            formatted_results.append({
                "title": item.get("title"),
                "link": item.get("link"),
                "snippet": item.get("snippet")
            })

        logger.info("搜索返回 %s 条结果", len(formatted_results))
        return formatted_results

    except Exception as e:
        logger.error("Google Search 失败: %s", e)
        return []
