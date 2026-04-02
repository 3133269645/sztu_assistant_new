# -*- coding: utf-8 -*-
"""Click, type, hover, scroll, keyboard."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from .config_loader import cfg_get
from .interactive_snapshot import get_playwright_page_state, parse_interactive_elements
from .selectors import LocatorAttempt, build_locator, build_locator_from_attempt, generate_locator_attempts, normalize_locator_request
from .stability import retry
from .state import get_page
from .utils import ensure_artifacts_dir, sleep_random as util_sleep_random


def _default_vision_goal(
    name: Optional[str],
    selector: Optional[str],
    role: Optional[str],
) -> str:
    if name and str(name).strip():
        return (
            f'通过截图与元素列表找到并点击「{name.strip()}」对应的链接或按钮；'
            "若在下拉菜单、折叠面板或被遮挡，先展开或滚动再点击。"
        )
    if selector and str(selector).strip():
        return f"通过截图与元素列表完成点击，匹配选择器/文案: {selector!r}"
    if role and str(role).strip():
        return f"通过截图与元素列表完成点击，role={role!r}"
    return "通过截图与元素列表完成当前页面所需的点击操作。"


def _wait_before_action(page: Any, timeout_ms: int) -> None:
    try:
        page.wait_for_load_state("domcontentloaded", timeout=min(timeout_ms, 15000))
    except Exception:
        pass
    try:
        page.wait_for_timeout(250)
    except Exception:
        pass


def _snapshot_page_signature(page: Any) -> Dict[str, Any]:
    signature: Dict[str, Any] = {}
    try:
        signature["url"] = page.url
    except Exception:
        signature["url"] = None
    try:
        signature["title"] = page.title()
    except Exception:
        signature["title"] = None
    return signature


def _score_element_for_side(item: Dict[str, Any], side_hint: Optional[str], viewport: Dict[str, float]) -> float:
    if not side_hint:
        return 0.0
    center = item.get("center") or {}
    x = float(center.get("x", 0.0) or 0.0)
    y = float(center.get("y", 0.0) or 0.0)
    width = max(float(viewport.get("width", 1.0) or 1.0), 1.0)
    height = max(float(viewport.get("height", 1.0) or 1.0), 1.0)
    if side_hint == "right":
        return x / width
    if side_hint == "left":
        return 1.0 - (x / width)
    if side_hint == "bottom":
        return y / height
    if side_hint == "top":
        return 1.0 - (y / height)
    return 0.0


def _choose_snapshot_candidate(page: Any, attempt: LocatorAttempt) -> Optional[Dict[str, Any]]:
    try:
        _, dom_json = get_playwright_page_state(page)
    except Exception:
        return None
    elements = parse_interactive_elements(dom_json)
    if not elements:
        return None
    try:
        viewport = page.viewport_size or {"width": 1280, "height": 720}
    except Exception:
        viewport = {"width": 1280, "height": 720}
    query_parts = [attempt.selector, attempt.name]
    query = " ".join(part for part in query_parts if part).casefold().strip()
    best: Optional[Tuple[float, Dict[str, Any]]] = None
    for item in elements:
        hay = " ".join(
            str(item.get(key, "")) for key in ("text", "attr", "tag")
        ).casefold()
        if not hay:
            continue
        text_score = 0.0
        if query and query in hay:
            text_score += 5.0
        if attempt.selector and attempt.selector.casefold() in hay:
            text_score += 2.5
        if attempt.name and attempt.name.casefold() in hay:
            text_score += 2.5
        if text_score <= 0:
            continue
        score = text_score + _score_element_for_side(item, attempt.side_hint, viewport)
        if best is None or score > best[0]:
            best = (score, item)
    return best[1] if best else None


def _verify_click_result(page: Any, before: Dict[str, Any], timeout_ms: int) -> Dict[str, Any]:
    try:
        page.wait_for_timeout(600)
    except Exception:
        pass
    after = _snapshot_page_signature(page)
    changed = False
    reason = "no_obvious_change"
    if before.get("url") != after.get("url"):
        changed = True
        reason = "url_changed"
    elif before.get("title") != after.get("title"):
        changed = True
        reason = "title_changed"
    else:
        try:
            active = page.evaluate(
                """
                () => {
                    const el = document.querySelector('[aria-selected="true"], [data-active="true"], .active, .is-active, .selected');
                    return el ? (el.innerText || el.getAttribute('aria-label') || el.className || '').trim() : '';
                }
                """
            )
            if active:
                changed = True
                reason = f"active_marker:{active[:80]}"
                after["active_marker"] = active
        except Exception:
            pass
    return {"verified": changed, "reason": reason, "before": before, "after": after}


def _capture_failure_screenshot(page: Any) -> Optional[str]:
    try:
        directory = ensure_artifacts_dir()
        path = f"{directory}/click_failure_{page.evaluate('() => Date.now()')}.png"
        page.screenshot(path=path, full_page=False, animations="disabled")
        return path
    except Exception:
        return None


def element_click(
    page_id: str,
    selector_type: str = "css",
    selector: Optional[str] = None,
    exact: bool = False,
    role: Optional[str] = None,
    name: Optional[str] = None,
    button: str = "left",
    click_count: int = 1,
    force: bool = False,
    timeout_ms: Optional[int] = None,
    retries: Optional[int] = None,
    retry_backoff_ms: Optional[int] = None,
    vision_fallback_on_failure: bool = False,
    vision_goal: Optional[str] = None,
    vision_max_steps: int = 18,
    js_click_fallback: bool = True,
    js_click_only: bool = False,
) -> Dict[str, Any]:
    _, page = get_page(page_id)
    timeout_ms = int(cfg_get("timeout_ms", 30000) if timeout_ms is None else timeout_ms)
    retries = int(cfg_get("retries", 1) if retries is None else retries)
    retry_backoff_ms = int(cfg_get("retry_backoff_ms", 500) if retry_backoff_ms is None else retry_backoff_ms)
    normalized = normalize_locator_request(
        selector_type=selector_type,
        selector=selector,
        exact=exact,
        role=role,
        name=name,
    )
    attempts = generate_locator_attempts(
        selector_type=selector_type,
        selector=selector,
        exact=exact,
        role=role,
        name=name,
    )
    if not attempts:
        raise ValueError(
            "No clickable locator candidate was generated. Provide selector, role/name, or text intent. "
            f"selector_type={normalized['selector_type']}, selector_empty={normalized['selector_was_empty']}"
        )

    click_meta: Dict[str, Any] = {
        "selector_normalized": normalized,
        "attempted_strategies": [],
        "used_js_click": False,
        "used_snapshot_fallback": False,
    }

    btn = (button or "left").lower()
    is_left = btn == "left"

    def _perform_js_click(el: Any) -> None:
        n = max(1, min(int(click_count), 10))
        for _ in range(n):
            el.evaluate("node => node.click()", timeout=timeout_ms)

    def _perform_click(locator: Any, attempt: LocatorAttempt) -> Dict[str, Any]:
        el = locator.first
        before = _snapshot_page_signature(page)

        def operation() -> bool:
            _wait_before_action(page, timeout_ms)
            try:
                el.wait_for(state="attached", timeout=min(timeout_ms, 10000))
            except Exception:
                pass
            try:
                el.scroll_into_view_if_needed(timeout=min(timeout_ms, 10000))
            except Exception:
                pass
            try:
                el.wait_for(state="visible", timeout=min(timeout_ms, 5000))
            except Exception:
                pass
            if js_click_only:
                if not is_left:
                    raise ValueError("js_click_only only supports button=left")
                _perform_js_click(el)
                click_meta["used_js_click"] = True
                return True
            want_force = bool(force)
            try:
                el.click(button=button, click_count=int(click_count), force=want_force, timeout=timeout_ms)
                return True
            except Exception:
                if not want_force:
                    try:
                        el.click(button=button, click_count=int(click_count), force=True, timeout=timeout_ms)
                        return True
                    except Exception:
                        pass
                if js_click_fallback and is_left:
                    _perform_js_click(el)
                    click_meta["used_js_click"] = True
                    return True
                raise

        retry(operation, retries=retries, backoff_ms=retry_backoff_ms)
        verification = _verify_click_result(page, before, timeout_ms)
        result: Dict[str, Any] = {"ok": True, "verification": verification, "final_strategy": attempt.to_dict()}
        if click_meta.get("used_js_click"):
            result["used_js_click"] = True
        if not verification.get("verified"):
            result["warning"] = "Click executed but no strong post-click change was detected."
        return result

    errors: List[Dict[str, Any]] = []
    for attempt in attempts:
        record = attempt.to_dict()
        click_meta["attempted_strategies"].append(record)
        try:
            locator = build_locator_from_attempt(page, attempt)
            count = 0
            try:
                count = locator.count()
            except Exception:
                count = 0
            if count <= 0 and attempt.side_hint:
                candidate = _choose_snapshot_candidate(page, attempt)
                if candidate and candidate.get("id"):
                    locator = page.locator(f'[data-ai-id="{candidate["id"]}"]')
                    click_meta["used_snapshot_fallback"] = True
                    record["snapshot_candidate"] = candidate
                    return {
                        **_perform_click(locator, attempt),
                        "page_id": page_id,
                        "attempted_strategies": click_meta["attempted_strategies"],
                        "used_snapshot_fallback": True,
                    }
            if count <= 0:
                errors.append({"attempt": record, "error": "locator matched 0 elements"})
                continue
            result = _perform_click(locator, attempt)
            result.update(
                {
                    "page_id": page_id,
                    "attempted_strategies": click_meta["attempted_strategies"],
                    "used_snapshot_fallback": click_meta["used_snapshot_fallback"],
                }
            )
            return result
        except Exception as exc:
            errors.append({"attempt": record, "error": str(exc)})

    screenshot_path = _capture_failure_screenshot(page)
    if not vision_fallback_on_failure:
        raise RuntimeError(
            "element_click failed after trying locator candidates. "
            f"attempts={errors}; screenshot_path={screenshot_path}"
        )
    from .visual_loop import visual_continue_on_page

    goal = (vision_goal or "").strip() or _default_vision_goal(name, selector, role)
    vis = visual_continue_on_page(
        page_id,
        goal=goal,
        max_steps=max(1, int(vision_max_steps)),
    )
    api_missing = vis.startswith("Simple-task API is not configured")
    err_vis = vis.startswith("Visual browsing error:")
    exhausted = vis.startswith("Stopped: max steps")
    return {
        "ok": not api_missing and not err_vis and not exhausted,
        "page_id": page_id,
        "dom_click_failed": True,
        "vision_fallback": True,
        "vision_result": vis,
        "attempted_strategies": click_meta["attempted_strategies"],
        "errors": errors,
        "selector_normalized": normalized,
        "screenshot_path": screenshot_path,
        "recommended_next_step": "Inspect screenshot_path or use page_interactive_snapshot for a fresh DOM+visual check.",
    }


def element_type(
    page_id: str,
    selector_type: str = "css",
    selector: Optional[str] = None,
    text: str = "",
    exact: bool = False,
    role: Optional[str] = None,
    name: Optional[str] = None,
    clear_first: bool = True,
    delay_ms_per_char: int = 0,
    timeout_ms: Optional[int] = None,
) -> Dict[str, Any]:
    _, page = get_page(page_id)
    timeout_ms = int(cfg_get("timeout_ms", 30000) if timeout_ms is None else timeout_ms)
    locator = build_locator(page, selector_type=selector_type, selector=selector, exact=exact, role=role, name=name)
    if clear_first:
        try:
            locator.first.fill("", timeout=timeout_ms)
        except Exception:
            locator.first.click(timeout=timeout_ms)
            page.keyboard.press("Control+A")
            page.keyboard.press("Backspace")
    if delay_ms_per_char and delay_ms_per_char > 0:
        locator.first.type(text, delay=int(delay_ms_per_char), timeout=timeout_ms)
    else:
        locator.first.fill(text, timeout=timeout_ms)
    return {"ok": True, "typed": len(text)}


def page_scroll(page_id: str, dx: int = 0, dy: int = 800) -> Dict[str, Any]:
    _, page = get_page(page_id)
    page.mouse.wheel(int(dx), int(dy))
    return {"ok": True, "dx": int(dx), "dy": int(dy)}


def element_hover(
    page_id: str,
    selector_type: str = "css",
    selector: Optional[str] = None,
    exact: bool = False,
    role: Optional[str] = None,
    name: Optional[str] = None,
    timeout_ms: Optional[int] = None,
) -> Dict[str, Any]:
    _, page = get_page(page_id)
    timeout_ms = int(cfg_get("timeout_ms", 30000) if timeout_ms is None else timeout_ms)
    locator = build_locator(page, selector_type=selector_type, selector=selector, exact=exact, role=role, name=name)
    locator.first.hover(timeout=timeout_ms)
    return {"ok": True}


def page_keyboard(page_id: str, keys: str) -> Dict[str, Any]:
    _, page = get_page(page_id)
    if not keys:
        raise ValueError("keys is required")
    sequence = [key.strip() for key in keys.split(",") if key.strip()]
    for key in sequence:
        page.keyboard.press(key)
    return {"ok": True, "sent": sequence}


def sleep_random(min_ms: int = 120, max_ms: int = 420) -> Dict[str, Any]:
    return util_sleep_random(min_ms=min_ms, max_ms=max_ms)
