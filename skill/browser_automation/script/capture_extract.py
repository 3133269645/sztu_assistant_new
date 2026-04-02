# -*- coding: utf-8 -*-
"""Screenshots and page/element extraction."""

from __future__ import annotations

import base64
import os
import uuid
from typing import Any, Dict, Optional

from .config_loader import cfg_get
from .selectors import build_locator
from .state import get_page
from .utils import ensure_artifacts_dir


def _effective_screenshot_timeout_ms(timeout_ms: Optional[int]) -> int:
    """
    Chromium 截图阶段会等待字体等，过短的 timeout（如 10s）易报
    waiting for fonts to load。0 表示按 Playwright 语义关闭超时。
    """
    raw = int(cfg_get("timeout_ms", 30000) if timeout_ms is None else timeout_ms)
    if raw <= 0:
        return raw
    floor = int(cfg_get("screenshot_timeout_min_ms", 30000))
    return max(raw, floor)


def page_screenshot(
    page_id: str,
    full_page: bool = True,
    selector_type: str = "css",
    selector: Optional[str] = None,
    exact: bool = False,
    role: Optional[str] = None,
    name: Optional[str] = None,
    timeout_ms: Optional[int] = None,
    as_base64: bool = False,
) -> Dict[str, Any]:
    _, page = get_page(page_id)
    eff_ms = _effective_screenshot_timeout_ms(timeout_ms)
    directory = ensure_artifacts_dir()
    path = os.path.join(directory, f"screenshot_{uuid.uuid4().hex[:10]}.png")
    shot_kw: Dict[str, Any] = {
        "path": path,
        "timeout": eff_ms,
        "animations": "disabled",
    }
    if selector:
        locator = build_locator(page, selector_type=selector_type, selector=selector, exact=exact, role=role, name=name)
        locator.first.screenshot(**shot_kw)
    else:
        page.screenshot(full_page=bool(full_page), **shot_kw)
    result: Dict[str, Any] = {"ok": True, "path": path}
    if as_base64:
        with open(path, "rb") as file:
            result["base64"] = base64.b64encode(file.read()).decode("ascii")
    return result


def page_extract(
    page_id: str,
    mode: str = "text",
    selector_type: str = "css",
    selector: Optional[str] = None,
    exact: bool = False,
    role: Optional[str] = None,
    name: Optional[str] = None,
    attribute: Optional[str] = None,
    timeout_ms: Optional[int] = None,
) -> Dict[str, Any]:
    _, page = get_page(page_id)
    timeout_ms = int(cfg_get("timeout_ms", 30000) if timeout_ms is None else timeout_ms)
    extract_mode = (mode or "text").lower()
    if extract_mode not in {"text", "html", "inner_text", "inner_html", "attribute"}:
        raise ValueError("mode 仅支持 text/html/inner_text/inner_html/attribute")
    if selector:
        locator = build_locator(page, selector_type=selector_type, selector=selector, exact=exact, role=role, name=name)
        if extract_mode == "inner_text":
            content = locator.first.inner_text(timeout=timeout_ms)
        elif extract_mode == "inner_html":
            content = locator.first.inner_html(timeout=timeout_ms)
        elif extract_mode == "attribute":
            if not attribute:
                raise ValueError("when mode=attribute, attribute name is required")
            content = locator.first.get_attribute(attribute, timeout=timeout_ms)
        elif extract_mode == "html":
            content = locator.first.evaluate("el => el.outerHTML", timeout=timeout_ms)
        else:
            content = locator.first.text_content(timeout=timeout_ms)
    else:
        if extract_mode == "html":
            content = page.content()
        else:
            content = page.inner_text("body", timeout=timeout_ms)
    if isinstance(content, str):
        content = content.strip()
    return {"ok": True, "mode": extract_mode, "content": content}
