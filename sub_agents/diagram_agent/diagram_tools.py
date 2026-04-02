# =============================================================================
# 画图子 Agent 的工具实现：思维导图生成（Mermaid mindmap + 图片链接）
# =============================================================================

import base64
import json
from typing import Any, Dict, Optional

from Config.api_key_config import get_simple_client, get_simple_config
from token_consume import token_tracker


def _encode_mermaid_for_ink(mermaid_code: str) -> str:
    """mermaid.ink /img、/svg 路径段：URL-safe Base64，无 padding。"""
    return base64.urlsafe_b64encode(mermaid_code.encode("utf-8")).decode("ascii").rstrip("=")


def _mermaid_to_image_url(
    mermaid_code: str,
    *,
    image_type: str = "png",
    scale: float = 2.0,
    bg_color: Optional[str] = None,
) -> str:
    """
    mermaid.ink 栅格图（默认 PNG + scale=2，缓解默认 PNG 在高分屏上发糊）。
    scale / bgColor 为 mermaid.ink 查询参数；极老实例若不支持 scale 可改回仅 type=png。
    """
    encoded = _encode_mermaid_for_ink(mermaid_code)
    q = f"type={image_type}&scale={scale}"
    if bg_color:
        q += f"&bgColor={bg_color}"
    return f"https://mermaid.ink/img/{encoded}?{q}"


def _mermaid_to_svg_url(mermaid_code: str) -> str:
    """矢量 SVG，任意缩放清晰；浏览器 Markdown 图片 ![](svg_url) 通常可直接展示。"""
    encoded = _encode_mermaid_for_ink(mermaid_code)
    return f"https://mermaid.ink/svg/{encoded}"


def draw_mindmap(topic: str, description: Optional[str] = None) -> Dict[str, Any]:
    """
    根据主题（及可选描述）生成思维导图的 Mermaid 代码与图片链接。
    当前仅支持 Mermaid mindmap 语法；后续可扩展其他图类型。
    """
    topic = (topic or "").strip() or "未命名主题"
    desc = (description or "").strip()

    system = """你只输出合法的 Mermaid 思维导图代码，不要输出任何解释、markdown 代码块或其它文字。
使用 mindmap 语法，根节点为用户给的主题，子节点根据主题合理展开若干分支与层级。
为观感更清晰：第一行写 %%{init: {'theme':'neutral'}}%%，再换行写 mindmap（配色更干净）；各节点文字尽量短，层级不超过 4 级，避免渲染后字号过小、图糊。
格式示例：
%%{init: {'theme':'neutral'}}%%
mindmap
  root((主题))
    A
      A1
      A2
    B
      B1
    C
输出时不要用 ```mermaid 包裹，直接输出从 %%{init 或 mindmap 开始的一整段。"""

    user = f"请为以下主题生成思维导图。\n主题：{topic}"
    if desc:
        user += f"\n补充说明或希望包含的要点：{desc}"

    try:
        c = get_simple_client()
        cfg = get_simple_config()
        if not c or not cfg.get("model"):
            return {
                "success": False,
                "error": "未配置 API，无法生成思维导图",
                "topic": topic,
            }
        resp = c.chat.completions.create(
            model=cfg["model"],
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        )
        token_tracker.record("diagram_agent.generate_mindmap", resp)
        raw = (resp.choices[0].message.content or "").strip()
        # 去掉可能的 ```mermaid 与 ```
        if raw.startswith("```"):
            lines = raw.split("\n")
            if lines[0].lower().startswith("```mermaid"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            raw = "\n".join(lines)
        stripped = raw.lstrip()
        if not (
            stripped.lower().startswith("mindmap")
            or stripped.startswith("%%{")
        ):
            raw = "%%{init: {'theme':'neutral'}}%%\nmindmap\n  " + topic.replace("\n", " ").strip() + "\n    " + raw
        image_url = _mermaid_to_image_url(raw)
        svg_url = _mermaid_to_svg_url(raw)
        return {
            "success": True,
            "topic": topic,
            "mermaid": raw,
            "image_url": image_url,
            "svg_url": svg_url,
        }
    except Exception as e:
        return {
            "success": False,
            "error": str(e),
            "topic": topic,
        }
