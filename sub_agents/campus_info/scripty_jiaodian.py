# =============================================================================
# 技大焦点新闻：增量爬虫与标题语义检索
# =============================================================================

import os
import re
from typing import Dict, List, Set
from urllib.parse import urljoin

import numpy as np
import requests
from bs4 import BeautifulSoup

from Config.api_key_config import get_simple_client
from Logs.logs import setup_logging
from token_consume import token_tracker

logger = setup_logging()


def run_sztu_news_spider_incremental(start_page: int = 109) -> None:
    """
    增量爬取技大焦点新闻：从 start_page 起，若某页首条已存在则整页跳过，否则抓取该页并继续；
    遇空页结束主循环后再抓取首页补新。
    """

    BASE_URL = "https://www.sztu.edu.cn/"
    HEADERS = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36 Edg/141.0.0.0'
    }
    # 确保路径兼容
    _PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    OUTPUT_DIR = os.path.join(_PROJECT_ROOT, "data", "text_技大焦点")
    TITLE_LIST_FILE = "text_title_list.txt"
    TITLE_LIST_PATH = os.path.join(OUTPUT_DIR, TITLE_LIST_FILE)

    def clean_title(title: str) -> str:
        """去掉标题前的序号（如 "1. xxx"）。"""
        return re.sub(r'^\d+\.\s*', '', title).strip()

    def load_existing_titles(path: str):
        """从标题列表文件中加载已有标题集合与条数。"""
        titles: Set[str] = set()
        count = 0
        if os.path.exists(path):
            with open(path, 'r', encoding='utf-8') as f:
                for line in f:
                    if re.match(r'^\d+\.', line.strip()):
                        count += 1
                        titles.add(clean_title(line.strip()))
        return titles, count

    def fetch_list_page(url: str) -> str:
        """请求列表页 HTML 并返回文本。"""
        response = requests.get(url, headers=HEADERS, timeout=10)
        response.raise_for_status()
        response.encoding = 'utf-8'
        return response.text

    def parse_list_page(html_content: str) -> List[Dict]:
        """解析列表页 HTML，提取文章链接、标题与摘要。"""
        if not html_content:
            return []
        soup = BeautifulSoup(html_content, 'html.parser')
        list_items = soup.select('li > a')
        extracted = []
        for item_a in list_items:
            relative_href = item_a.get('href')
            full_url = urljoin(BASE_URL, relative_href) if relative_href else None
            h3_tag = item_a.select_one('.yy-ifo h3')
            title = h3_tag.text.strip() if h3_tag else 'N/A'
            p_tag = item_a.select_one('.yy-ifo p')
            summary = p_tag.text.strip() if p_tag else 'N/A'
            if full_url and title != 'N/A':
                extracted.append({'full_url': full_url, 'title': title, 'summary': summary})
        return extracted

    def fetch_detail_page_and_parse(url: str):
        """请求详情页并解析正文与日期，返回 (正文文本, 日期字符串)。"""
        response = requests.get(url, headers=HEADERS, timeout=10)
        response.raise_for_status()
        response.encoding = 'utf-8'
        soup = BeautifulSoup(response.text, 'html.parser')

        content_container = soup.find(class_='content-pg')
        if not content_container:
            content_container = soup.find('form', attrs={'name': '_newscontent_fromname'})
        if not content_container:
            return None, "N/A"

        date_str = "未知日期"
        date_p = content_container.find('div', class_='c-ifo')
        if date_p:
            date_match = re.search(r'时间:\s*(\d{4}/\d{2}/\d{2})', date_p.get_text())
            date_str = date_match.group(1).replace('/', '-') if date_match else "未知日期"

        all_paragraphs = content_container.find_all('p')
        cleaned_text_lines = []
        EXCLUDE_CLASSES = ['flex', 'bounce']
        EXCLUDE_TEXTS = ['信息来源:', '供稿', '编辑', '浏览量:', '图片来源', 'HIGHLIGHTS']

        for p_tag in all_paragraphs:
            p_text = p_tag.get_text(strip=True)
            tag_classes = p_tag.get('class', [])
            if not p_text or any(cls in tag_classes for cls in EXCLUDE_CLASSES) or \
                    any(text_fragment in p_text for text_fragment in EXCLUDE_TEXTS) or \
                    re.match(r'^\d{4}-\d{2}-\d{2}$', p_text):
                continue
            if date_p and date_p.find(text=p_text, recursive=True):
                continue
            cleaned_text_lines.append(p_text)

        full_content = "\n\n".join(cleaned_text_lines)
        return full_content, date_str

    def save_article_file(title: str, content: str, date_str: str) -> bool:
        safe_title = re.sub(r'[\\/:*?"<>|]', '', title).strip()
        filename = f"{safe_title}.txt"
        filepath = os.path.join(OUTPUT_DIR, filename)
        if os.path.exists(filepath):
            logger.info("文章已存在，跳过保存: %s", filename)
            return False
        os.makedirs(OUTPUT_DIR, exist_ok=True)
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(f"【标题】: {title}\n")
            f.write(f"【日期】: {date_str}\n\n")
            f.write(content)
        logger.info("文章文件已保存: %s", filepath)
        return True

    def append_title_list(new_titles: List[str], existing_count: int) -> None:
        """将新抓取的标题追加到标题列表文件。"""
        os.makedirs(OUTPUT_DIR, exist_ok=True)
        mode = 'a'
        with open(TITLE_LIST_PATH, mode, encoding='utf-8') as f:
            if existing_count == 0:
                f.write("--- 文章标题列表 ---\n\n")
            start_index = existing_count + 1
            for idx, title in enumerate(new_titles):
                f.write(f"{start_index + idx}. {title}\n")

    def process_news_list(news_list: List[Dict], existing_titles: Set[str], newly_processed_titles: List[str]) -> None:
        """遍历新闻列表，抓取详情并保存新文章，更新已有标题集合。"""
        for item in news_list:
            title = item['title']
            cleaned = clean_title(title)
            if cleaned in existing_titles:
                logger.info("标题已存在，跳过: %s", cleaned)
                continue
            content, date_str = fetch_detail_page_and_parse(item['full_url'])
            if content and content.strip():
                if save_article_file(title, content, date_str):
                    newly_processed_titles.append(title)
                    existing_titles.add(cleaned)
            else:
                logger.warning("跳过保存: %s，详情页内容为空", title)

    logger.info("增量爬虫开始，起始页: %s", start_page)
    existing_titles, existing_count = load_existing_titles(TITLE_LIST_PATH)
    newly_processed_titles: List[str] = []

    page = start_page
    while True:
        target_url = urljoin(BASE_URL, f"jdjd/xyxw/{page}.htm")
        try:
            list_html = fetch_list_page(target_url)
            news_list = parse_list_page(list_html)
        except Exception as e:
            logger.error("抓取列表页失败 (%s): %s", target_url, e)
            break

        if not news_list:
            logger.info("第 %s 页为空，结束主循环后尝试首页", page)
            break
        has_new = any(clean_title(item["title"]) not in existing_titles for item in news_list)
        if not has_new:
            logger.info("第 %s 页全部已存在，跳过整页", page)
            page += 1
            continue

        logger.info("第 %s 页存在新内容，开始完整爬取", page)
        process_news_list(news_list, existing_titles, newly_processed_titles)
        page += 1

    # 主循环结束后再抓取首页，补漏最新一条
    homepage_url = "https://www.sztu.edu.cn/jdjd/xyxw.htm"
    try:
        homepage_html = fetch_list_page(homepage_url)
        homepage_list = parse_list_page(homepage_html)
    except Exception as e:
        logger.error("抓取首页失败 (%s): %s", homepage_url, e)
        homepage_list = []

    if homepage_list:
        first_home_cleaned = clean_title(homepage_list[0]['title'])
        if first_home_cleaned in existing_titles:
            logger.info("首页首条已存在，跳过首页")
        else:
            logger.info("首页发现新内容，开始爬取首页列表")
            process_news_list(homepage_list, existing_titles, newly_processed_titles)
    else:
        logger.info("首页未获取到新闻数据")

    if newly_processed_titles:
        append_title_list(newly_processed_titles, existing_count)
        logger.info("增量爬取完成，新增 %s 篇文章", len(newly_processed_titles))
    else:
        logger.info("增量爬取完成，本次未新增文章")


EMBEDDING_MODEL = "text-embedding-3-small"
_PROJECT_ROOT_2 = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CONTENT_BASE_DIR = os.path.join(_PROJECT_ROOT_2, "data", "text_技大焦点")
TITLE_LIST_FILE = os.path.join(CONTENT_BASE_DIR, "text_title_list.txt")


def search_jiaodian_news(query_text: str, top_k: int = 3) -> List[Dict]:
    """
    对技大焦点标题做语义检索，返回最相似的 top_k 条及对应全文内容。
    """
    client = get_simple_client()
    if not client:
        logger.error("未配置简单任务 API，无法进行语义检索")
        return []

    try:
        with open(TITLE_LIST_FILE, 'r', encoding='utf-8') as f:
            titles_list = [line.strip() for line in f if line.strip()]
    except FileNotFoundError:
        logger.error("文件未找到: %s", TITLE_LIST_FILE)
        return []

    if not titles_list:
        return []
    all_texts = titles_list + [query_text]
    try:
        response = client.embeddings.create(
            input=all_texts,
            model=EMBEDDING_MODEL
        )
        token_tracker.record("campus_info.scripty_jiaodian.embedding", response, call_type="embedding")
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
    run_sztu_news_spider_incremental(start_page=109)
    user_query = "运动会"

    logger.info("检索开始: %s", user_query)

    results_with_content = search_jiaodian_news(
        query_text=user_query,
        top_k=3
    )

    if results_with_content:
        for i, res in enumerate(results_with_content):
            logger.info("Ranking %s: 相似度=%s, 标题=%s, 内容前100字=%s", i + 1, res['score'], res['title'], res['content'][:100])
    else:
        logger.warning("未能找到相似内容或发生错误")