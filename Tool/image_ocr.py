# =============================================================================
# 图片识别：支持本地路径、URL、data URL，调用多模态模型进行 OCR/描述
# =============================================================================

import base64
import os
from typing import Optional

import requests

from Config.api_key_config import get_simple_client, get_simple_config
from General_functions.utils import resolve_and_validate_path
from Logs.logs import setup_logging
from token_consume import token_tracker

logger = setup_logging()

# 单张图片最大 5MB，避免请求过大
MAX_IMAGE_BYTES = 5 * 1024 * 1024


def _read_image_bytes(image_input: str) -> Optional[bytes]:
    """从 data URL、网络 URL 或本地路径读取图片为字节，并校验大小。"""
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

    if data is None:
        resolved = resolve_and_validate_path(image_input, "file")
        if resolved is None:
            logger.error("无效的图片路径或URL: %s", image_input)
            return None
        with open(resolved, "rb") as f:
            data = f.read()
        if len(data) > MAX_IMAGE_BYTES:
            logger.error("本地图片过大")
            return None

    return data


def encode_image_to_data_url(image_input: str) -> Optional[str]:
    """将图片转为 base64 data URL，供多模态 API 使用。"""
    image_bytes = _read_image_bytes(image_input)
    if image_bytes is None:
        return None

    base64_data = base64.b64encode(image_bytes).decode("utf-8")
    return f"data:image/jpeg;base64,{base64_data}"


def call_image_ocr(
    image_input: str,
    question: str = "这张图片里有什么？请详细描述。",
    model: Optional[str] = None,
) -> str:
    """调用多模态模型对图片进行识别，返回对指定问题的文本回答。"""
    data_url = encode_image_to_data_url(image_input)
    if data_url is None:
        return "图片读取或编码失败。"

    client = get_simple_client()
    if not client:
        return "配置错误: 请在设置中完成简单任务 API 配置"
    if model is None:
        model = (get_simple_config() or {}).get("model") or "gpt-4o"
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
        token_tracker.record("Tool.image_ocr.analyze_image", response)
        return response.choices[0].message.content or ""
    except Exception as exc:
        logger.error("识别失败: %s", exc)
        return f"API 调用失败：{exc}"


def analyze_image(
    image_input: str,
    prompt: str = "请用简洁、准确、总结性的方式描述图片的关键内容和细节。重要信息不要遗漏。",
) -> Optional[str]:
    """对外提供的图片分析接口：按给定 prompt 描述图片内容并返回文本。"""
    result = call_image_ocr(image_input, question=prompt)
    if result.startswith("API 调用失败"):
        return result

    return result


if __name__ == "__main__":
    sample_image = r"https://www.sztu.edu.cn/nyimages/abimg4.jpg"
    analysis_prompt = "请用简洁、准确、总结性的方式描述图片内容，重要信息不要遗漏。"
    print(analyze_image(sample_image, analysis_prompt))