# -*- coding: utf-8 -*-
"""Browser session lifecycle (Playwright)."""

from __future__ import annotations

from typing import Any, Dict, Optional

from .config_loader import cfg_get
from .state import get_session, pop_session, register_page, register_session


def ensure_playwright() -> None:
    try:
        from playwright.sync_api import sync_playwright  # noqa: F401
    except Exception as exc:
        raise RuntimeError(
            "Playwright is not available. Install with: pip install playwright && python -m playwright install\n"
            f"Underlying error: {exc}"
        )


def browser_launch(
    headless: Optional[bool] = None,
    browser: Optional[str] = None,
    user_agent: Optional[str] = None,
    viewport: Optional[Dict[str, int]] = None,
    proxy: Optional[Dict[str, str]] = None,
    locale: Optional[str] = None,
    timezone: Optional[str] = None,
    slow_mo: Optional[int] = None,
    stealth_level: Optional[int] = None,
) -> Dict[str, Any]:
    ensure_playwright()
    from playwright.sync_api import sync_playwright

    # 默认有头浏览器，便于观察自动化；无界面环境可在参数或 skill 配置中设 headless=true
    headless = bool(cfg_get("headless", False) if headless is None else headless)
    browser = (browser or cfg_get("browser", "chromium") or "chromium").lower()
    slow_mo = int(cfg_get("slow_mo", 0) if slow_mo is None else slow_mo)
    stealth_level = int(cfg_get("stealth_level", 1) if stealth_level is None else stealth_level)

    playwright = sync_playwright().start()
    if browser == "chromium":
        instance = playwright.chromium.launch(headless=headless, slow_mo=slow_mo)
    elif browser == "firefox":
        instance = playwright.firefox.launch(headless=headless, slow_mo=slow_mo)
    elif browser == "webkit":
        instance = playwright.webkit.launch(headless=headless, slow_mo=slow_mo)
    else:
        playwright.stop()
        raise ValueError("browser must be one of: chromium, firefox, webkit")

    context_kwargs: Dict[str, Any] = {}
    effective_ua = user_agent if user_agent is not None else cfg_get("user_agent", None)
    if effective_ua:
        context_kwargs["user_agent"] = effective_ua
    effective_viewport = viewport if viewport is not None else cfg_get("viewport", None)
    if isinstance(effective_viewport, dict) and "width" in effective_viewport and "height" in effective_viewport:
        context_kwargs["viewport"] = {
            "width": int(effective_viewport["width"]),
            "height": int(effective_viewport["height"]),
        }
    effective_locale = locale if locale is not None else cfg_get("locale", None)
    if effective_locale:
        context_kwargs["locale"] = effective_locale
    effective_timezone = timezone if timezone is not None else cfg_get("timezone", None)
    if effective_timezone:
        context_kwargs["timezone_id"] = effective_timezone
    if proxy:
        context_kwargs["proxy"] = proxy
    if stealth_level and browser == "chromium":
        context_kwargs.setdefault("java_script_enabled", True)

    context = instance.new_context(**context_kwargs)
    session_id = register_session(playwright, instance, context)
    return {
        "session_id": session_id,
        "browser": browser,
        "headless": headless,
        "stealth_level": stealth_level,
        "context": {
            "user_agent": effective_ua,
            "viewport": context_kwargs.get("viewport"),
            "locale": effective_locale,
            "timezone": effective_timezone,
        },
    }


def browser_connect(endpoint: str, connect_type: str = "cdp") -> Dict[str, Any]:
    ensure_playwright()
    from playwright.sync_api import sync_playwright

    if not endpoint:
        raise ValueError("endpoint is required")
    mode = (connect_type or "cdp").lower()
    playwright = sync_playwright().start()
    if mode == "cdp":
        browser = playwright.chromium.connect_over_cdp(endpoint)
    elif mode == "ws":
        browser = playwright.chromium.connect(endpoint)
    else:
        playwright.stop()
        raise ValueError("connect_type must be cdp or ws")
    context = browser.contexts[0] if getattr(browser, "contexts", None) else browser.new_context()
    session_id = register_session(playwright, browser, context)
    return {"session_id": session_id, "connect_type": mode}


def browser_close(session_id: str) -> Dict[str, Any]:
    session = pop_session(session_id)
    if not session:
        return {"closed": False, "reason": "session_not_found"}
    try:
        try:
            session.context.close()
        except Exception:
            pass
        try:
            session.browser.close()
        except Exception:
            pass
        try:
            session.playwright.stop()
        except Exception:
            pass
    finally:
        pass
    return {"closed": True, "session_id": session_id}


def page_new(session_id: str) -> Dict[str, Any]:
    session = get_session(session_id)
    page = session.context.new_page()
    page_id = register_page(session_id, page)
    return {"page_id": page_id}
