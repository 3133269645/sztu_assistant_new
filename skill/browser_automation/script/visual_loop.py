# -*- coding: utf-8 -*-
"""Playwright + vision model loop (ported from legacy browser_agent; no Selenium)."""

from __future__ import annotations

import json
import logging
import os
import time
from typing import Any, Dict, List, Optional

from Config.api_key_config import get_simple_client, get_simple_config
from General_functions.utils import extract_json_from_text, get_project_root
from prompt.Browser_agent_prompt import browser_agent_system_prompt
from token_consume import token_tracker

from .browser_session import ensure_playwright
from .interactive_snapshot import (
    build_window_context_playwright,
    get_playwright_page_state,
)

logger = logging.getLogger(__name__)

# 浏览器视觉循环（截图+多模态）使用的模型；未配置时与 simple.model 链式回退，最终默认 gpt-4o
DEFAULT_VISION_MODEL = "gpt-4o"


def _wait_document_ready(page: Any, timeout_ms: float = 15000.0) -> None:
    try:
        page.wait_for_load_state("load", timeout=timeout_ms / 1000.0)
    except Exception:
        logger.warning("wait load timed out; continuing")


def _parse_switch_tab_target(target: Any, num_pages: int) -> Optional[int]:
    if target is None:
        return None
    if isinstance(target, str) and target.strip().lower() == "last":
        return num_pages - 1 if num_pages else None
    try:
        idx = int(target)
    except (TypeError, ValueError):
        try:
            idx = int(float(target))
        except (TypeError, ValueError):
            return None
    return idx if idx >= 0 else None


def _sync_focus_after_interaction(context: Any, pages_before: List[Any], active: List[Any]) -> None:
    """active[0] is the current page; switch to newest page if a new tab opened."""
    time.sleep(0.25)
    after = list(context.pages)
    if len(after) > len(pages_before):
        active[0] = after[-1]
        try:
            active[0].wait_for_load_state("domcontentloaded", timeout=15000)
        except Exception:
            pass
        time.sleep(0.4)
        return
    try:
        active[0].wait_for_load_state("load", timeout=15000)
    except Exception:
        pass
    time.sleep(0.35)


def _vision_loop(
    context: Any,
    active: List[Any],
    goal: str,
    max_steps: int,
    *,
    client: Any,
    model: str,
    token_event_name: str,
) -> str:
    """
    Screenshot + DOM → vision model → actions. active[0] is the focused page (updated on new tab).
    """
    action_history: List[str] = []
    for step in range(max(1, int(max_steps))):
        logger.info("--- vision step %s ---", step + 1)
        cur = active[0]
        screenshot_b64, dom_json = get_playwright_page_state(cur)
        window_ctx = build_window_context_playwright(list(context.pages), cur)
        history_str = "\n".join([f"Step {i + 1}: {act}" for i, act in enumerate(action_history)])

        user_content: List[Dict[str, Any]] = [
            {
                "type": "text",
                "text": (
                    f"Goal: {goal}\n\n"
                    f"=== Browser tabs (use this to see which tab is focused) ===\n{window_ctx}\n\n"
                    f"=== Action history ===\n{history_str}\n\n"
                    f"=== Current page (focused tab only) — interactive elements ===\n{dom_json}"
                ),
            },
            {
                "type": "image_url",
                "image_url": {"url": f"data:image/png;base64,{screenshot_b64}", "detail": "high"},
            },
        ]

        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": browser_agent_system_prompt},
                {"role": "user", "content": user_content},
            ],
            max_tokens=500,
        )
        token_tracker.record(token_event_name, response)
        action_text = (response.choices[0].message.content or "").strip()
        logger.info("model action: %s", action_text[:500])

        try:
            action_data = extract_json_from_text(action_text)
            action_history.append(json.dumps(action_data, ensure_ascii=False))
            action_type = action_data.get("action")
            target = action_data.get("target")
            content = action_data.get("content")

            if action_type == "CLICK":
                pages_before = list(context.pages)
                loc = cur.locator(f'[data-ai-id="{target}"]')
                loc.first.click(timeout=15000, force=True)
                logger.info("clicked: %s", target)
                _sync_focus_after_interaction(context, pages_before, active)
                cur = active[0]

            elif action_type == "TYPE":
                pages_before = list(context.pages)
                loc = cur.locator(f'[data-ai-id="{target}"]')
                text = content or ""
                submit_with_enter = False
                if text.endswith("\n"):
                    submit_with_enter = True
                    text = text[:-1]
                elif text.endswith("\\n"):
                    submit_with_enter = True
                    text = text[:-2]
                loc.first.fill(text, timeout=15000)
                if submit_with_enter:
                    loc.first.press("Enter")
                logger.info("typed on %s: %s", target, text[:80])
                _sync_focus_after_interaction(context, pages_before, active)
                cur = active[0]

            elif action_type == "SWITCH_TAB":
                pages = list(context.pages)
                idx = _parse_switch_tab_target(target, len(pages))
                if idx is None or idx >= len(pages):
                    logger.warning("SWITCH_TAB invalid target=%r; page count=%s", target, len(pages))
                else:
                    active[0] = pages[idx]
                    active[0].bring_to_front()
                    _wait_document_ready(active[0])
                    time.sleep(0.35)

            elif action_type == "SCROLL":
                scroll_amount = 500
                direction = (target or "down").strip().lower()
                if direction == "up":
                    scroll_amount = -500
                cur.evaluate(f"() => window.scrollBy(0, {scroll_amount})")
                time.sleep(1.0)

            elif action_type == "EXTRACT_CONTENT":
                cur = active[0]
                if content == "image_url" and target:
                    try:
                        el = cur.locator(f'[data-ai-id="{target}"]').first
                        img_url = el.get_attribute("src") or el.get_attribute("href")
                        if not img_url:
                            bg = el.evaluate(
                                "e => window.getComputedStyle(e).getPropertyValue('background-image')"
                            )
                            if bg and "url(" in bg:
                                part = bg.split("url(")[1]
                                img_url = part.strip().strip('"').strip("'").split(")")[0]
                        if img_url:
                            return f"IMAGE_URL: {img_url}"
                    except Exception as exc:
                        logger.warning("image URL extract failed, falling back to scroll screenshots: %s", exc)

                time.sleep(2.0)
                timestamp = time.strftime("%Y%m%d_%H%M%S")
                save_dir = os.path.join(get_project_root(), "captured_content")
                os.makedirs(save_dir, exist_ok=True)
                output_data: List[str] = []
                for i in range(3):
                    filename = os.path.join(save_dir, f"screenshot_{timestamp}_{i + 1}.png")
                    cur.screenshot(path=filename, full_page=False, timeout=30000, animations="disabled")
                    output_data.append(os.path.abspath(filename))
                    last_height = cur.evaluate("() => document.body.scrollHeight")
                    scroll_top = cur.evaluate("() => window.scrollY + window.innerHeight")
                    if scroll_top >= last_height:
                        break
                    cur.evaluate("() => window.scrollBy(0, window.innerHeight)")
                    time.sleep(1.0)
                return f"Captured {len(output_data)} screenshot(s):\n" + "\n".join(output_data)

            elif action_type == "DONE":
                return "Task finished."

        except json.JSONDecodeError:
            logger.error("model output is not valid JSON: %s", action_text[:300])
        except Exception as exc:
            logger.error("action failed: %s", exc)

    return "Stopped: max steps reached without completion."


def _vision_client_and_model() -> tuple[Optional[Any], str]:
    client = get_simple_client()
    cfg = get_simple_config()
    model = (
        (cfg.get("vision_model") or "").strip()
        or (cfg.get("model") or "").strip()
        or DEFAULT_VISION_MODEL
    )
    return client, model


def visual_continue_on_page(page_id: str, goal: str, max_steps: int = 20) -> str:
    """
    Run the vision loop on an **existing** session page (same window as browser_launch; visible by default).
    Use after DOM-based click fails (overlays, menus, hidden items). Does not open a second browser.
    """
    from .state import get_page, get_session

    ensure_playwright()
    client, model = _vision_client_and_model()
    if not client:
        return "Simple-task API is not configured. Configure it in settings before using visual browsing."

    session_id, page = get_page(page_id)
    session = get_session(session_id)
    try:
        page.bring_to_front()
    except Exception:
        pass
    active: List[Any] = [page]
    logger.info("visual_continue_on_page goal: %s", goal)
    try:
        return _vision_loop(
            session.context,
            active,
            goal,
            max_steps,
            client=client,
            model=model,
            token_event_name="skill.browser_automation.visual_continue_on_page",
        )
    except Exception as exc:
        logger.exception("visual_continue_on_page failed")
        return f"Visual browsing error: {exc}"


def visual_browser_run(
    goal: str,
    url: str,
    headless: bool = False,
    max_steps: int = 30,
) -> str:
    """
    From url, loop screenshot + interactive DOM → vision model → actions until EXTRACT_CONTENT/DONE or max steps.
    Uses simple-task API and Browser_agent_prompt (same JSON actions as legacy agent).
    """
    ensure_playwright()
    client, model = _vision_client_and_model()
    if not client:
        return "Simple-task API is not configured. Configure it in settings before using visual browsing."

    from playwright.sync_api import sync_playwright

    pw = None
    browser = None
    try:
        pw = sync_playwright().start()
        browser = pw.chromium.launch(headless=bool(headless), slow_mo=0)
        context = browser.new_context(viewport={"width": 1280, "height": 720})
        page = context.new_page()
        active: List[Any] = [page]

        logger.info("Navigating: %s", url)
        active[0].goto(url, wait_until="load", timeout=60000)
        _wait_document_ready(active[0])
        time.sleep(0.5)
        logger.info("Goal: %s", goal)

        return _vision_loop(
            context,
            active,
            goal,
            max_steps,
            client=client,
            model=model,
            token_event_name="skill.browser_automation.visual_browser_run",
        )
    except Exception as exc:
        logger.exception("visual_browser_run failed")
        return f"Visual browsing error: {exc}"
    finally:
        if browser is not None:
            try:
                browser.close()
            except Exception:
                pass
        if pw is not None:
            try:
                pw.stop()
            except Exception:
                pass
