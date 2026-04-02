# -*- coding: utf-8 -*-
"""Viewport screenshot + interactive element list (shared with visual loop; also a standalone tool)."""

from __future__ import annotations

import base64
import json
import os
import time
import uuid
from typing import Any, Dict, List, Optional

from .config_loader import cfg_get
from .state import get_page, get_session
from .utils import ensure_artifacts_dir

# Same interactive-element heuristic as legacy Selenium browser_agent (pairs with Browser_agent_prompt).
INTERACTIVE_ELEMENTS_JS = r"""
() => {
    function getInteractiveElements() {
        const elements = document.querySelectorAll('*');
        let items = [];
        function isVisible(el) {
            const rect = el.getBoundingClientRect();
            const style = window.getComputedStyle(el);
            return rect.width > 0 && rect.height > 0 &&
                   style.visibility !== 'hidden' &&
                   style.display !== 'none' &&
                   style.opacity !== '0';
        }
        function isInteractive(el) {
            const tag = el.tagName.toLowerCase();
            if (['button', 'a', 'input', 'select', 'textarea'].includes(tag)) return true;
            if (el.getAttribute('role') === 'button') return true;
            if (el.onclick) return true;
            const style = window.getComputedStyle(el);
            if (style.cursor === 'pointer') return true;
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
            if (!isVisible(el)) return;
            if (!isInteractive(el)) return;
            let tempId = el.getAttribute('data-ai-id');
            if (!tempId) {
                tempId = "ai_" + idCounter++;
                el.setAttribute('data-ai-id', tempId);
            }
            let rect = el.getBoundingClientRect();
            let label = el.innerText ? el.innerText.slice(0, 80).replace(/\n/g, ' ').trim() : '';
            if (!label) {
                label = el.getAttribute('aria-label') ||
                        el.getAttribute('title') ||
                        el.getAttribute('placeholder') ||
                        el.getAttribute('alt') || '';
            }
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
                    x: Math.round(rect.x),
                    y: Math.round(rect.y),
                    width: Math.round(rect.width),
                    height: Math.round(rect.height),
                    right: Math.round(rect.right),
                    bottom: Math.round(rect.bottom)
                },
                center: {
                    x: Math.round(rect.x + rect.width / 2),
                    y: Math.round(rect.y + rect.height / 2)
                }
            });
        });
        return JSON.stringify(items);
    }
    return getInteractiveElements();
}
"""


def get_playwright_page_state(page: Any) -> tuple[str, str]:
    """Return (screenshot_base64, interactive_elements_json)."""
    png = page.screenshot(type="png", full_page=False, animations="disabled")
    b64 = base64.b64encode(png).decode("ascii")
    dom_json = page.evaluate(INTERACTIVE_ELEMENTS_JS)
    if not isinstance(dom_json, str):
        dom_json = str(dom_json)
    return b64, dom_json


def parse_interactive_elements(dom_json: str) -> List[Dict[str, Any]]:
    try:
        data = json.loads(dom_json)
    except Exception:
        return []
    if not isinstance(data, list):
        return []
    items: List[Dict[str, Any]] = []
    for item in data:
        if isinstance(item, dict):
            items.append(item)
    return items


def build_window_context_playwright(pages: List[Any], current: Any) -> str:
    """List tab titles and URLs; mark the focused page."""
    if not pages:
        return "(no pages)"
    lines: List[str] = []
    for i, p in enumerate(pages):
        try:
            title = (p.title() or "").strip() or "(untitled)"
            page_url = (p.url or "").strip()
        except Exception:
            title, page_url = "(read error)", ""
        mark = "  <- focused" if p == current else ""
        lines.append(f"  [{i}] {title[:70]} | {page_url[:140]}{mark}")
    return f"{len(pages)} tab(s)/window(s):\n" + "\n".join(lines)


def page_interactive_snapshot(
    page_id: str,
    include_window_context: bool = True,
) -> Dict[str, Any]:
    """
    For an existing page: viewport screenshot (base64) + interactive elements JSON + optional tab list.
    Does not call a vision model.
    """
    session_id, page = get_page(page_id)
    session = get_session(session_id)
    b64, dom_json = get_playwright_page_state(page)
    out: Dict[str, Any] = {
        "ok": True,
        "page_id": page_id,
        "session_id": session_id,
        "screenshot_base64": b64,
        "interactive_elements_json": dom_json,
    }
    if include_window_context:
        plist = list(session.context.pages)
        out["window_context"] = build_window_context_playwright(plist, page)
    return out


def page_scroll_capture(
    page_id: str,
    max_screens: int = 3,
) -> Dict[str, Any]:
    """
    Scroll viewport and capture one screenshot per screen (default max 3), under artifacts/scroll_capture.
    """
    _, page = get_page(page_id)
    max_screens = max(1, min(int(max_screens or 3), 10))
    timeout_ms = int(cfg_get("timeout_ms", 30000))
    shot_to = max(timeout_ms, int(cfg_get("screenshot_timeout_min_ms", 30000)))
    directory = ensure_artifacts_dir()
    sub = os.path.join(directory, "scroll_capture")
    os.makedirs(sub, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    paths: List[str] = []
    page.wait_for_load_state("domcontentloaded", timeout=timeout_ms)
    time.sleep(0.5)
    for i in range(max_screens):
        path = os.path.join(sub, f"scroll_{stamp}_{i + 1}_{uuid.uuid4().hex[:8]}.png")
        page.screenshot(path=path, full_page=False, timeout=shot_to, animations="disabled")
        paths.append(os.path.abspath(path))
        last_height = page.evaluate("() => document.body.scrollHeight")
        scroll_top = page.evaluate("() => window.scrollY + window.innerHeight")
        if scroll_top >= last_height:
            break
        page.evaluate("() => window.scrollBy(0, window.innerHeight)")
        time.sleep(1.0)
    return {"ok": True, "page_id": page_id, "paths": paths, "count": len(paths)}
