import base64
import os
from typing import Optional

import requests
from dotenv import load_dotenv

from openai import OpenAI
from prompt.Knowledge_base_factor_selection_prompt import Knowledge_base_factor_selection_prompt
from Logs.logs import setup_logging

load_dotenv()
logger = setup_logging()


_api_key = os.getenv("OPENAI_API_KEY_2")

client = OpenAI(api_key=_api_key)

MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5MB 上限，防止请求过大

def _read_image_bytes(image_input: str) -> Optional[bytes]:
    """读取图片为bytes (支持URL或本地路径)，并检查大小限制"""
    data: Optional[bytes] = None
    if image_input.startswith("data:image/"):
        try:
            base64_part = image_input.split(",", 1)[1]
            data = base64.b64decode(base64_part)
        except Exception:
            logger.error("data URL 解析失败")
            return None

    if image_input.startswith(("http://", "https://")):
        resp = requests.get(image_input, timeout=10)
        if resp.status_code == 200:
            content_type = resp.headers.get("Content-Type", "").lower()
            if content_type.startswith("image/"):
                if "Content-Length" in resp.headers and int(resp.headers["Content-Length"]) > MAX_IMAGE_BYTES:
                    logger.error("图片过大")
                    return None
                data = resp.content
                if len(data) > MAX_IMAGE_BYTES:
                    logger.error("图片内容超过 %s 字节", MAX_IMAGE_BYTES)
                    return None
            else:
                logger.error("非图片 MIME: %s", content_type)
        else:
            logger.error("下载失败: %s", resp.status_code)

    if data is None and os.path.exists(image_input):
        with open(image_input, "rb") as f:
            data = f.read()
        if len(data) > MAX_IMAGE_BYTES:
            logger.error("本地图片过大")
            return None

    if data is None:
        logger.error("无效的图片路径或URL: %s", image_input)
        return None

    return data


def encode_image_to_data_url(image_input: str) -> Optional[str]:
    """将图片转换为 data URL"""
    image_bytes = _read_image_bytes(image_input)
    if image_bytes is None:
        return None

    base64_data = base64.b64encode(image_bytes).decode("utf-8")
    return f"data:image/jpeg;base64,{base64_data}"


def call_image_ocr(
    image_input: str,
    question: str = "这张图片里有什么？请详细描述。",
    model: str = "gpt-4o",
) -> str:
    """调用多模态模型识别图片内容"""
    data_url = encode_image_to_data_url(image_input)
    if data_url is None:
        return "图片读取或编码失败。"

    logger.info("开始识别图片: model=%s", model)
    try:
        response = client.chat.completions.create(
            model=model,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": question},
                        {"type": "image_url", "image_url": {"url": data_url, "detail": "high"}},
                    ],
                }
            ],
            max_tokens=1000,
        )
        return response.choices[0].message.content or ""
    except Exception as exc:
        logger.error("识别失败: %s", exc)
        return f"API 调用失败：{exc}"


def analyze_image(
    image_input: str,
    prompt: str = "请用简洁、准确、总结性的方式描述图片的关键内容和细节。重要信息不要遗漏。",
) -> Optional[str]:
    """分析图片并保存结果到对应分类文件"""
    result = call_image_ocr(image_input, question=prompt)
    if result.startswith("API 调用失败"):
        return result

    return result


if __name__ == "__main__":
    # 示例脚本：可输入本地路径或图片 URL
    user_input = "帮我分析"
    sample_image = r"https://www.sztu.edu.cn/nyimages/abimg4.jpg"
    analysis_prompt = "请用简洁、准确、总结性的方式描述图片内容，重要信息不要遗漏。"
    output_filename = "../data/"
    print(analyze_image(sample_image, analysis_prompt))