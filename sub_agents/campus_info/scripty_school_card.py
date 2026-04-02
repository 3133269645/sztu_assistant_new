# =============================================================================
# 校园一卡通：爬取办事指南列表与标题语义检索
# =============================================================================

import os
import re
from typing import Dict, List
from urllib.parse import urljoin

import numpy as np
import requests
from bs4 import BeautifulSoup

from Config.api_key_config import get_simple_client
from Logs.logs import setup_logging
from token_consume import token_tracker

logger = setup_logging()


def run_sztu_news_spider():
    """
    爬取校园一卡通板块列表页，将文章链接与标题保存为 txt，并生成标题列表文件。
    """
    BASE_URL = "https://it.sztu.edu.cn/"
    TARGET_URL = urljoin(BASE_URL, "xxfw1/xyykt.htm")
    HEADERS = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36 Edg/141.0.0.0'
    }
    OUTPUT_DIR = "../data/text_校园一卡通"
    TITLE_LIST_FILE = "text_title_list.txt"

    logger.info("目标URL: %s", TARGET_URL)
    logger.info("-" * 50)

    def fetch_list_page(url, headers):
        """请求列表页 HTML，失败返回 None。"""
        try:
            response = requests.get(url, headers=headers, timeout=10)
            response.raise_for_status()
            response.encoding = 'utf-8'
            logger.info("成功获取列表页内容")
            return response.text
        except requests.RequestException as e:
            logger.error("爬取列表页失败: %s", e)
            return None

    def parse_list_page(html_content, base_url):
        """从列表页解析出文章链接、卡片标题与日期。"""
        soup = BeautifulSoup(html_content, 'html.parser')
        list_items_a = soup.select('a:has(div.text)')

        extracted_data = []
        for item_a in list_items_a:
            relative_href = item_a.get('href')
            title_attr = item_a.get('title')
            full_url = urljoin(base_url, relative_href) if relative_href else None
            title_text = item_a.select_one('h6').text.strip() if item_a.select_one('h6') else 'N/A'
            date_summary = item_a.select_one('p').text.strip() if item_a.select_one('p') else 'N/A'

            if full_url and (title_attr or title_text != 'N/A'):
                extracted_data.append({
                    'full_url': full_url,
                    'title': title_text ,
                    'date_summary': date_summary
                })


        return extracted_data


    def save_article_file(title, url):
        """将标题与链接写入单篇 txt 文件。"""
        safe_title = re.sub(r'[\\/:*?"<>|]', '', title).strip()
        filename = f"{safe_title}.txt"
        filepath = os.path.join(OUTPUT_DIR, filename)

        try:
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(f"【标题】: {title}\n")
                f.write(f"【网址】: {url}\n\n")

            logger.info("文件已保存: %s", filepath.replace(OUTPUT_DIR + os.path.sep, ""))
            return True
        except Exception as e:
            logger.error("文件保存失败 (%s): %s", filename, e)
            return False

    def update_title_list(all_titles):
        """将全部已处理标题写入标题列表文件。"""
        filepath = os.path.join(OUTPUT_DIR, TITLE_LIST_FILE)

        try:
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write("--- 文章标题列表 (按爬取顺序) ---\n\n")
                for index, title in enumerate(all_titles):
                    f.write(f"{index + 1}. {title}\n")  # 从 1 开始编号
            logger.info("标题列表文件已更新: %s", filepath)
        except Exception as e:
            logger.error("标题列表保存失败: %s", e)

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    list_html = fetch_list_page(TARGET_URL, HEADERS)
    news_list = parse_list_page(list_html, BASE_URL)
    logger.info("列表页解析: %s 条", len(news_list))
    if not news_list:
        return

    logger.info("准备处理 %s 篇文章", len(news_list))
    processed_titles = []
    for item in news_list:
        title = item['title']
        url = item['full_url']
        if save_article_file(title, url):
            processed_titles.append(title)
    if processed_titles:
        update_title_list(processed_titles)


EMBEDDING_MODEL = "text-embedding-3-small"
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CONTENT_BASE_DIR = os.path.join(_PROJECT_ROOT, "data", "text_校园一卡通")
TITLE_LIST_FILE = os.path.join(CONTENT_BASE_DIR, "text_title_list.txt")


def search_school_card_text(query_text: str, top_k: int = 3) -> List[Dict]:
    """对校园一卡通标题做语义检索，返回最相似的 top_k 条及对应文件内容。"""
    client = get_simple_client()
    if not client:
        logger.error("未配置简单任务 API，无法进行语义检索")
        return []

    try:
        with open(TITLE_LIST_FILE, 'r', encoding='utf-8') as f:
            titles_list = [line.strip() for line in f if line.strip()]
    except FileNotFoundError:
        logger.error("未找到文件: %s", TITLE_LIST_FILE)
        return []

    if not titles_list:
        return []
    all_texts = titles_list + [query_text]
    try:
        response = client.embeddings.create(
            input=all_texts,
            model=EMBEDDING_MODEL
        )
        token_tracker.record("campus_info.scripty_school_card.embedding", response, call_type="embedding")
    except Exception as e:
        logger.error("Embedding 失败: %s", e)
        return []

    title_embeddings = np.array([item.embedding for item in response.data[:-1]])
    query_vector = np.array(response.data[-1].embedding)
    similarity_scores = np.dot(title_embeddings, query_vector)
    ranked_indices = np.argsort(similarity_scores)[::-1]

    final_results = []

    for i in range(min(top_k, len(titles_list))):
        index = ranked_indices[i]
        title = titles_list[index]
        score = round(float(similarity_scores[index]), 4)

        cleaned_title = re.sub(r"^\d+\.\s*", "", title)

        file_name = f"{cleaned_title.strip()}.txt"
        full_path = os.path.join(CONTENT_BASE_DIR, file_name)
        full_content = "内容读取失败"
        try:
            if os.path.exists(full_path):
                with open(full_path, 'r', encoding='utf-8') as f:
                    full_content = f.read()
        except Exception as e:
            full_content = f"读取错误: {e}"

        final_results.append({
            "title": cleaned_title.strip(),
            "score": score,
            "content": full_content
        })

    return final_results


if __name__ == '__main__':

    user_query = "校园卡如何使用微信充值"

    logger.info("检索开始: %s", user_query)

    results_with_content = search_school_card_text(
        query_text=user_query,
        top_k=2
    )

    if results_with_content:
        for i, res in enumerate(results_with_content):
            logger.info("Ranking %s: 相似度=%s, 标题=%s, 内容前100字=%s", i + 1, res['score'], res['title'], res['content'][:100])
    else:
        logger.warning("未能找到相似内容或发生错误")


