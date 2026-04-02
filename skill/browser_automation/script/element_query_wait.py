# -*- coding: utf-8 -*-
"""Element query and wait helpers."""

from __future__ import annotations

from typing import Any, Dict, Optional

from .config_loader import cfg_get
from .selectors import build_locator, first_bbox_and_text, normalize_selector_type
from .stability import retry
from .state import get_page


def _effective_wait_timeout_ms(timeout_ms: Optional[int]) -> int:
    """过短的 timeout 易导致 visible 等待失败（慢网、字体、首屏外元素）；0 表示不限制。"""
    raw = int(cfg_get("timeout_ms", 30000) if timeout_ms is None else timeout_ms)
    if raw <= 0:
        return raw
    floor = int(cfg_get("wait_timeout_min_ms", 30000))
    return max(raw, floor)


def element_query(
    page_id: str,
    selector_type: str = "css",
    selector: Optional[str] = None,
    exact: bool = False,
    role: Optional[str] = None,
    name: Optional[str] = None,
    timeout_ms: Optional[int] = None,
    limit: int = 5,
) -> Dict[str, Any]:
    _, page = get_page(page_id)
    timeout_ms = int(cfg_get("timeout_ms", 30000) if timeout_ms is None else timeout_ms)
    locator = build_locator(page, selector_type=selector_type, selector=selector, exact=exact, role=role, name=name)
    count = 0
    try:
        count = locator.count()
    except Exception:
        count = 0
    bbox, text, visible = first_bbox_and_text(locator, timeout_ms=timeout_ms)
    normalized = normalize_selector_type(selector_type)
    if normalized == "role":
        suggested = f"role={role}, name={name}" if name else f"role={role}"
    elif selector:
        suggested = selector if normalized == "css" else f"{normalized}={selector}"
    else:
        suggested = None
    return {
        "page_id": page_id,
        "selector_type": normalized,
        "selector": selector,
        "count": int(count),
        "first": {"visible": visible, "bbox": bbox, "text": text},
        "suggested_selector": suggested,
        "limit": int(limit),
    }


def element_wait(
    page_id: str,
    selector_type: str = "css",
    selector: Optional[str] = None,
    exact: bool = False,
    role: Optional[str] = None,
    name: Optional[str] = None,
    state: str = "visible",
    timeout_ms: Optional[int] = None,
    retries: Optional[int] = None,
    retry_backoff_ms: Optional[int] = None,
) -> Dict[str, Any]:
    _, page = get_page(page_id)
    timeout_ms = _effective_wait_timeout_ms(timeout_ms)
    retries = int(cfg_get("retries", 1) if retries is None else retries)
    retry_backoff_ms = int(cfg_get("retry_backoff_ms", 500) if retry_backoff_ms is None else retry_backoff_ms)
    target_state = (state or "visible").lower()
    if target_state not in {"attached", "detached", "visible", "hidden", "enabled"}:
        raise ValueError("state must be attached, detached, visible, hidden, or enabled")
    locator = build_locator(page, selector_type=selector_type, selector=selector, exact=exact, role=role, name=name)

    def _scroll_then_wait_visible(el: Any) -> None:
        el.wait_for(state="attached", timeout=timeout_ms)
        try:
            el.scroll_into_view_if_needed(timeout=min(timeout_ms, 15000))
        except Exception:
            pass
        el.wait_for(state="visible", timeout=timeout_ms)

    def operation():
        el = locator.first
        if target_state == "enabled":
            _scroll_then_wait_visible(el)
            el.wait_for(state="enabled", timeout=timeout_ms)
            return True
        if target_state == "visible":
            _scroll_then_wait_visible(el)
            return True
        el.wait_for(state=target_state, timeout=timeout_ms)
        return True

    retry(operation, retries=retries, backoff_ms=retry_backoff_ms)
    return {"ok": True, "page_id": page_id, "state": target_state}
