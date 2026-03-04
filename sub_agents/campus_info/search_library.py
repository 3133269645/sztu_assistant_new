# =============================================================================
# 图书馆检索：调用馆藏系统接口获取补全建议与主题推荐
# =============================================================================

from typing import Any, Dict
from urllib.parse import quote

import requests

from Logs.logs import setup_logging

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Accept': 'application/json, text/plain, */*'
}

logger = setup_logging()


def search_library_data(keyword: str) -> Dict[str, Any]:
    """
    根据关键词请求图书馆 OPAC 的补全接口与主题推荐接口，返回 suggest_data 与 recommend_data。
    """
    encoded_keyword = quote(keyword)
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


if __name__ == "__main__":
    print(search_library_data("人工智能"))
