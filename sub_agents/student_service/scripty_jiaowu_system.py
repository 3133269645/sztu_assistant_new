# =============================================================================
# 教务系统成绩查询：Selenium 登录取 Cookie，Requests 请求成绩页并解析表格
# =============================================================================

import time
from typing import Dict, List, Optional

import requests
from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from Logs.logs import setup_logging

YOUR_LOGIN_URL = "https://auth.sztu.edu.cn/idp/authcenter/ActionAuthChain?entityId=jiaowu"
logger = setup_logging()


def get_login_cookies(driver, login_url, username, password):
    """
    使用 Selenium 打开统一认证登录页，输入账号密码登录，等待跳转至教务后提取 Cookies。
    """
    logger.info("打开登录页面: %s", login_url)
    driver.get(login_url)

    try:
        username_field = WebDriverWait(driver, 15).until(
            EC.presence_of_element_located((By.ID, "j_username"))
        )
        password_field = driver.find_element(By.ID, "j_password")
        username_field.clear()
        username_field.send_keys(username)

        password_field.clear()
        password_field.send_keys(password)

        LOGIN_BUTTON_XPATH = "//button[contains(@onclick, 'authen1Form')]"
        login_button = driver.find_element(By.XPATH, LOGIN_BUTTON_XPATH)

        logger.info("尝试点击登录")
        login_button.click()
        WebDriverWait(driver, 20).until(
            EC.url_contains("jsxsd")
        )
        # 增加一个短暂的隐式等待，确保页面完全稳定，特别是 Cookie 完全加载
        time.sleep(2)

        # 提取 Cookies
        cookies = driver.get_cookies()
        logger.info("Selenium 登录成功，Cookies 已提取")
        return cookies

    except Exception as e:
        logger.error("Selenium 登录失败或超时: %s", e)
        return None


def get_scores_via_requests(cookies_list, kksj: str = ""):
    """
    将 Selenium 取得的 Cookies 注入 Session，先 GET 成绩查询页建立会话，再 POST 获取成绩 HTML。
    kksj 为空则查全部学期，否则查指定学期。
    """
    s = requests.Session()
    for cookie in cookies_list:
        s.cookies.set(cookie['name'], cookie['value'])

    # 2. 先 GET 访问成绩查询页面，建立会话（重要！）
    QUERY_PAGE_URL = "https://jwxt.sztu.edu.cn/jsxsd/kscj/cjcx_query?zylx="
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36 Edg/141.0.0.0',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7',
        'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
        'Upgrade-Insecure-Requests': '1',
    }
    
    logger.info("先访问成绩查询页面建立会话: %s", QUERY_PAGE_URL)
    query_response = s.get(QUERY_PAGE_URL, headers=headers)
    
    if query_response.status_code != 200:
        logger.error("访问成绩查询页面失败，状态码: %s", query_response.status_code)
        return None
    query_html = query_response.text
    if '登录' in query_html or 'login' in query_html.lower() or 'j_username' in query_html:
        logger.error("访问成绩查询页面时返回了登录页面，Cookies 可能已失效")
        logger.error("返回 HTML 前200字符: %s", query_html[:200])
        return None
    
    logger.info("成功访问成绩查询页面，会话已建立")

    # 3. 构造 POST 请求参数 (Payload)
    SCORE_URL = "https://jwxt.sztu.edu.cn/jsxsd/kscj/cjcx_list?ccc=0&ss="
    payload = {
        'cxfs': '1',
        'kksj': kksj if kksj else '',
        'kcxz': '',
        'kcmc': '',
        'xsfs': 'all',
    }
    if kksj:
        logger.info("查询指定学期: %s", kksj)
    else:
        logger.info("查询所有学期")

    # 4. 构造 POST 请求头（使用正确的 Referer）
    logger.info("发送 POST 请求到成绩接口: %s", SCORE_URL)
    post_headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36 Edg/141.0.0.0',
        'Referer': 'https://jwxt.sztu.edu.cn/jsxsd/kscj/cjcx_query?zylx=',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7',
        'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
        'Content-Type': 'application/x-www-form-urlencoded',
        'Origin': 'https://jwxt.sztu.edu.cn',
        'Upgrade-Insecure-Requests': '1',
        'Sec-Fetch-Site': 'same-origin',
        'Sec-Fetch-Mode': 'navigate',
        'Sec-Fetch-Dest': 'iframe',
    }

    response = s.post(SCORE_URL, data=payload, headers=post_headers)

    if response.status_code == 200:
        html_content = response.text
        if '登录' in html_content or 'login' in html_content.lower() or 'j_username' in html_content:
            logger.error("POST 请求返回了登录页面，会话可能已失效")
            logger.error("返回 HTML 前200字符: %s", html_content[:200])
            return None
        
        logger.info("成绩查询成功，返回 HTML 长度: %d 字符", len(html_content))
        return html_content
    else:
        logger.error("成绩查询失败，状态码: %s", response.status_code)
        logger.error("请检查 POST 请求的 URL、Headers 和 Payload")
        return None


# --- 4. HTML 解析函数 ---

def parse_score_table(score_html: str) -> List[Dict[str, str]]:
    """
    使用 BeautifulSoup 解析 HTML，提取 dataList 表格中的成绩数据。
    """
    soup = BeautifulSoup(score_html, 'html.parser')

    # 1. 定位到成绩表格
    score_table = soup.find('table', id='dataList')

    if not score_table:
        logger.error("HTML 中未找到 id='dataList' 表格")
        return []

    rows = score_table.find_all('tr')
    if '未查询到数据' in score_table.get_text():
        logger.info("查询结果为空，请检查查询条件")
        return []

    if len(rows) < 2:
        return []
    header = [th.get_text(strip=True) for th in rows[0].find_all('th')]
    data = []
    for row in rows[1:]:
        cells = row.find_all('td')
        if cells and len(cells) == len(header):
            row_data = [cell.get_text(strip=True) for cell in cells]
            data.append(dict(zip(header, row_data)))

    return data


def search_jiaowu_score(username: str, password: str, kksj: str = "") -> Optional[List[Dict[str, str]]]:
    """
    使用学号密码登录教务系统，查询成绩并解析为字典列表。kksj 为空查全部学期，否则查指定学期。
    """
    options = webdriver.ChromeOptions()
    options.add_argument("--headless")
    options.add_argument("--disable-gpu")
    driver = webdriver.Chrome(options=options)
    cookies = get_login_cookies(driver, YOUR_LOGIN_URL, username, password)
    driver.quit()
    if cookies:
        score_html = get_scores_via_requests(cookies, kksj=kksj)
        if score_html:
            return parse_score_table(score_html)

    return None