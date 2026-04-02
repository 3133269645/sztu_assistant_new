# -*- coding: utf-8 -*-
"""Page navigation (goto)."""

from __future__ import annotations

from typing import Any, Dict, Optional

from .config_loader import cfg_get
from .stability import page_wait_ready, retry
from .state import get_page


def page_goto(
    page_id: str,
    url: str,
    wait_until: str = "load",
    timeout_ms: Optional[int] = None,
    retries: Optional[int] = None,
    retry_backoff_ms: Optional[int] = None,
) -> Dict[str, Any]:
    _, page = get_page(page_id)
    if not url:
        raise ValueError("url 不能为空")
    wait_mode = (wait_until or "load").lower()
    if wait_mode not in {"load", "domcontentloaded", "networkidle"}:
        raise ValueError("wait_until must be load, domcontentloaded, or networkidle")
    timeout_ms = int(cfg_get("timeout_ms", 30000) if timeout_ms is None else timeout_ms)
    retries = int(cfg_get("retries", 1) if retries is None else retries)
    retry_backoff_ms = int(cfg_get("retry_backoff_ms", 500) if retry_backoff_ms is None else retry_backoff_ms)

    def operation():
        return page.goto(url, wait_until=wait_mode, timeout=timeout_ms)

    response = retry(operation, retries=retries, backoff_ms=retry_backoff_ms)
    status = None
    try:
        status = response.status if response else None
    except Exception:
        status = None
    readiness = page_wait_ready(
        page,
        timeout_ms=timeout_ms,
        wait_networkidle=bool(cfg_get("wait_networkidle", True)),
        dom_stable=bool(cfg_get("wait_dom_stable", True)),
    )
    return {"ok": True, "url": url, "status": status, "page_id": page_id, "readiness": readiness}
