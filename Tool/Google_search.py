import os
from typing import Dict, List

from dotenv import load_dotenv
from googleapiclient.discovery import build

from Logs.logs import setup_logging

# 加载环境变量 (用于安全存储 API 密钥)
load_dotenv()

# 从环境变量中获取密钥和 CSE ID
# 请确保在您的 .env 文件中设置这些变量
API_KEY = os.getenv("GOOGLE_API_KEY")
CSE_ID = os.getenv("GOOGLE_CSE_ID")

logger = setup_logging()


def google_search(query: str, num_results: int = 5) -> List[Dict]:
    """
    使用 Google Custom Search JSON API 执行网络搜索。
    依赖环境变量: GOOGLE_API_KEY, GOOGLE_CSE_ID。
    """
    if not API_KEY or not CSE_ID:
        logger.error("环境变量未设置: GOOGLE_API_KEY 或 GOOGLE_CSE_ID")
        return []

    logger.info("Google Search: %s (limit %s)", query, num_results)
    try:
        # 1. 构建服务
        service = build(
            "customsearch",
            "v1",
            developerKey=API_KEY
        )

        # 2. 执行搜索
        result = service.cse().list(
            q=query,
            cx=CSE_ID,
            num=min(num_results, 10)
        ).execute()

        # 3. 提取结果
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
