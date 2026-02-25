import json
from typing import Any, Dict
from urllib.parse import quote

import requests

from Logs.logs import setup_logging

# 预设的请求头
HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Accept': 'application/json, text/plain, */*'
}

logger = setup_logging()


def search_library_data(keyword: str) -> Dict[str, Any]:
    """
    获取图书馆系统的自动补全建议和主题推荐。
    """

    # 1. URL 编码
    encoded_keyword = quote(keyword)

    # 2. 构造 URL
    suggest_url = f"https://lib-opac.sztu.edu.cn/meta-local/opac/search/_suggest?fieldName=all&query={encoded_keyword}&size=7"
    recommend_url = f"https://lib-opac.sztu.edu.cn/meta-local/opac/commend/subject_loan?subject={encoded_keyword}&num=6"

    api_endpoints = {
        "suggest": suggest_url,
        "recommend": recommend_url
    }

    results: Dict[str, Any] = {
        "suggest_data": None,
        "recommend_data": None
    }

    logger.info("图书馆查询: %s", keyword)

    # 3. 执行请求
    for api_type, url in api_endpoints.items():
        try:
            logger.info("请求: %s", api_type)
            response = requests.get(url, headers=HEADERS, timeout=10)
            response.raise_for_status()

            data = response.json()
            extracted_data = data.get('data', [])

            if api_type == "suggest":
                results["suggest_data"] = extracted_data
            elif api_type == "recommend":
                results["recommend_data"] = extracted_data

        except Exception as e:
            logger.error("%s 请求失败: %s", api_type.upper(), e)

    return results


# --- 示例调用 ---
if __name__ == "__main__":
    TEST_KEYWORD = "人工智能"

    # 调用封装好的函数
    all_results = search_library_data(TEST_KEYWORD)

    # 打印返回结果的结构
    print("查询结果: %s", all_results)
