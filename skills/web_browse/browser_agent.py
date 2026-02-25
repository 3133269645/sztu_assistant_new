import os
import time
import base64
import json
import logging
from typing import Dict, Any, Optional, List, Union

from dotenv import load_dotenv
from selenium import webdriver
from selenium.webdriver.edge.service import Service as EdgeService
from selenium.webdriver.edge.options import Options as EdgeOptions
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from openai import OpenAI

from prompt.Browser_agent_prompt import browser_agent_system_prompt

# 配置日志
logger = logging.getLogger("BrowserAgent")

# 加载环境变量
load_dotenv()

def get_vision_client():
    """获取支持 Vision 的 OpenAI 客户端"""
    api_key = os.getenv("OPENAI_API_KEY_2") # 使用支持 Vision 的 Key
    if not api_key:
        logger.warning("未找到 OPENAI_API_KEY_2，尝试使用 OPENAI_API_KEY")
        api_key = os.getenv("OPENAI_API_KEY")
        
    return OpenAI(api_key=api_key, base_url="https://api.openai.com/v1") # 确保是官方或支持 Vision 的 endpoint

# 初始化浏览器
def init_driver(headless=False):
    edge_options = EdgeOptions()
    if headless:
        edge_options.add_argument("--headless")
    edge_options.add_argument("--disable-gpu")
    edge_options.add_argument("--window-size=1280,720")
    
    try:
        from webdriver_manager.microsoft import EdgeChromiumDriverManager
        service = EdgeService(EdgeChromiumDriverManager().install())
        driver = webdriver.Edge(service=service, options=edge_options)
    except Exception:
        # 回退到默认
        driver = webdriver.Edge(options=edge_options)
        
    return driver

# 获取页面截图和简化 DOM
def get_page_state(driver):
    # 截图
    screenshot_b64 = driver.get_screenshot_as_base64()
    
    # 简化的 DOM 提取脚本 (只提取可交互元素)
    js_script = """
    function getInteractiveElements() {
        // 1. 基础交互元素 + 广泛的容器扫描
        const elements = document.querySelectorAll('*');
        let items = [];
        
        // 辅助函数：检查是否可见
        function isVisible(el) {
            const rect = el.getBoundingClientRect();
            const style = window.getComputedStyle(el);
            return rect.width > 0 && rect.height > 0 && 
                   style.visibility !== 'hidden' && 
                   style.display !== 'none' && 
                   style.opacity !== '0';
        }

        // 辅助函数：检查是否是“疑似”交互元素
        function isInteractive(el) {
            const tag = el.tagName.toLowerCase();
            // A. 标准交互标签
            if (['button', 'a', 'input', 'select', 'textarea'].includes(tag)) return true;
            
            // B. 显式交互属性
            if (el.getAttribute('role') === 'button') return true;
            if (el.onclick) return true;
            
            // C. 视觉/CSS暗示 (最关键：鼠标手型)
            const style = window.getComputedStyle(el);
            if (style.cursor === 'pointer') return true;
            
            // D. 语义推测 (根据用户需求：搜索、查找等关键词)
            const attrStr = (el.className + ' ' + el.id).toLowerCase();
            if (attrStr.includes('search') || attrStr.includes('find') || 
                attrStr.includes('query') || attrStr.includes('icon') || 
                attrStr.includes('btn')) {
                return true;
            }
            
            return false;
        }

        let idCounter = 0;

        elements.forEach((el) => {
            // 过滤：必须可见且通过交互性检查
            if (!isVisible(el)) return;
            if (!isInteractive(el)) return;
            
            // 生成临时 ID
            let tempId = el.getAttribute('data-ai-id');
            if (!tempId) {
                tempId = "ai_" + idCounter++;
                el.setAttribute('data-ai-id', tempId);
            }
            
            // 提取文本：优先 innerText，其次是 title/aria/alt/placeholder
            let label = el.innerText ? el.innerText.slice(0, 50).replace(/\\n/g, ' ').trim() : '';
            if (!label) {
                label = el.getAttribute('aria-label') || 
                        el.getAttribute('title') || 
                        el.getAttribute('placeholder') || 
                        el.getAttribute('alt') || '';
            }
            
            // 提取关键属性
            let attrs = [];
            if (el.id) attrs.push('id=' + el.id);
            if (el.className && typeof el.className === 'string') attrs.push('class=' + el.className);
            if (el.getAttribute('type')) attrs.push('type=' + el.getAttribute('type'));
            if (el.getAttribute('role')) attrs.push('role=' + el.getAttribute('role'));

            items.push({
                id: tempId,
                tag: el.tagName.toLowerCase(),
                text: label,
                attr: attrs.join(' '), 
                rect: {
                    x: Math.round(el.getBoundingClientRect().x), 
                    y: Math.round(el.getBoundingClientRect().y)
                }
            });
        });
        return JSON.stringify(items);
    }
    return getInteractiveElements();
    """
    dom_json = driver.execute_script(js_script)
    return screenshot_b64, dom_json

def run_browser_agent(goal: str, url: str) -> Union[str, List[str]]:
    """
    启动浏览器 Agent 执行任务
    Args:
        goal: 用户的目标任务描述
        url: 起始 URL
    Returns:
        执行结果（字符串或截图路径列表）
    """
    client = get_vision_client()
    driver = init_driver(headless=False) # 有头模式方便观察
    try:
        logger.info(f"正在访问: {url}")
        driver.get(url)
        time.sleep(3) # 等待加载
        
        logger.info(f"目标任务: {goal}")
        
        action_history = []
        max_steps = 30
        for step in range(max_steps):
            logger.info(f"--- 步骤 {step + 1} ---")
            
            screenshot, dom_json = get_page_state(driver)
            
            history_str = "\n".join([f"Step {i+1}: {act}" for i, act in enumerate(action_history)])
            
            user_content = [
                {
                    "type": "text", 
                    "text": f"我的目标是：{goal}\n\n=== 已执行的历史操作 ===\n{history_str}\n\n=== 当前页面状态 ===\n可交互元素列表：\n{dom_json}"
                },
                {
                    "type": "image_url",
                    "image_url": {
                        "url": f"data:image/png;base64,{screenshot}",
                        "detail": "high" # 高清晰度模式
                    }
                }
            ]
            
            logger.info("正在请求大模型决策...")
            # 注意：需要确保使用的模型支持 Vision (如 gpt-4o)
            response = client.chat.completions.create(
                model="gpt-4o", 
                messages=[
                    {"role": "system", "content": browser_agent_system_prompt},
                    {"role": "user", "content": user_content}
                ],
                max_tokens=300
            )
            
            action_text = response.choices[0].message.content.strip()
            logger.info(f"模型决策: {action_text}")
            
            # 执行动作 (简单的解析器)
            try:
                # 清理可能的 markdown 标记
                clean_json = action_text.replace("```json", "").replace("```", "").strip()
                action_data = json.loads(clean_json)
                
                # 记录历史
                action_history.append(json.dumps(action_data, ensure_ascii=False))
                
                action_type = action_data.get("action")
                target = action_data.get("target")
                content = action_data.get("content")
                
                if action_type == "CLICK":
                    element = driver.find_element(By.CSS_SELECTOR, f'[data-ai-id="{target}"]')
                    try:
                        # 尝试常规点击
                        element.click()
                    except Exception as e:
                        # 如果点击被拦截，尝试 JS 强力点击
                        logger.warning(f"常规点击失败，尝试JS点击: {e}")
                        driver.execute_script("arguments[0].click();", element)
                    
                    logger.info(f"已点击元素: {target}")
                    time.sleep(2) # 等待点击后页面变化
                    
                elif action_type == "TYPE":
                    element = driver.find_element(By.CSS_SELECTOR, f'[data-ai-id="{target}"]')
                    element.clear()
                    
                    # 检查是否需要回车
                    if content.endswith("\\n"):
                        real_content = content[:-2] # 去掉 \n
                        element.send_keys(real_content)
                        element.send_keys(Keys.ENTER)
                        logger.info(f"已在 {target} 输入: {real_content} 并回车")
                    else:
                        element.send_keys(content)
                        logger.info(f"已在 {target} 输入: {content}")
                
                elif action_type == "SCROLL":
                    scroll_amount = 500
                    if target.lower() == "up":
                        scroll_amount = -500
                    driver.execute_script(f"window.scrollBy(0, {scroll_amount})")
                    logger.info(f"已滚动: {target}")
                    time.sleep(1)
                    
                elif action_type == "EXTRACT_CONTENT":
                    output_data = []
                    
                    # 模式B: 提取特定图片链接
                    if content == "image_url" and target:
                        try:
                            el = driver.find_element(By.CSS_SELECTOR, f'[data-ai-id="{target}"]')
                            # 优先找 src (img), 其次 href (a), 再次 style background-image
                            img_url = el.get_attribute("src") or el.get_attribute("href")
                            if not img_url:
                                # 尝试从 style 提取
                                style_bg = el.value_of_css_property("background-image")
                                if style_bg and "url(" in style_bg:
                                    img_url = style_bg.split('url("')[1].split('")')[0]
                            
                            if img_url:
                                logger.info(f"已提取图片链接: {img_url}")
                                return f"IMAGE_URL: {img_url}"
                            else:
                                logger.warning("未找到有效图片链接，转为截图模式")
                        except Exception as e:
                            logger.error(f"提取图片链接失败: {e}，转为截图模式")

                    # 模式A (默认): 滚动截图
                    logger.info("开始执行滚动截图 (Max 3 screens)...")
                    
                    time.sleep(2)
                    
                    timestamp = time.strftime("%Y%m%d_%H%M%S")
                    save_dir = "captured_content"
                    os.makedirs(save_dir, exist_ok=True)
                    
                    for i in range(3):
                        # 1. 截图
                        filename = f"{save_dir}/screenshot_{timestamp}_{i+1}.png"
                        driver.save_screenshot(filename)
                        output_data.append(os.path.abspath(filename))
                        logger.info(f"已保存截图: {filename}")
                        
                        # 2. 检查是否到底部
                        last_height = driver.execute_script("return document.body.scrollHeight")
                        scroll_top = driver.execute_script("return window.scrollY + window.innerHeight")
                        if scroll_top >= last_height:
                            logger.info("已到达页面底部")
                            break
                            
                        # 3. 滚动一屏
                        driver.execute_script("window.scrollBy(0, window.innerHeight)")
                        time.sleep(1) # 等待渲染

                    result_msg = f"已捕获 {len(output_data)} 张内容截图:\n" + "\n".join(output_data)
                    logger.info(result_msg)
                    return result_msg # 返回字符串以便 Agent 处理

                elif action_type == "DONE":
                    logger.info("任务结束，无输出")
                    return "任务完成"
                    
            except json.JSONDecodeError:
                logger.error(f"模型输出无法解析为JSON: {action_text}")
            except Exception as e:
                logger.error(f"执行动作失败: {e}")
                
        return "达到最大步数，任务未完成。"
        
    except Exception as e:
        logger.error(f"发生错误: {e}")
        return f"浏览器 Agent 发生错误: {str(e)}"
    finally:
        driver.quit()

