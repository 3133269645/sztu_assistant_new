# -*- coding: utf-8 -*-
"""High-level search site open → query → submit flow."""

from __future__ import annotations

import os
import re
import time
import uuid
from typing import Any, Dict, List, Optional, Tuple

from .browser_session import browser_close, browser_launch
from .capture_extract import page_extract, page_screenshot
from .config_loader import cfg_get
from .search_intent import parse_search_intent, site_home
from .selectors import build_locator
from .stability import maybe_start_trace, maybe_stop_trace, page_wait_ready
from .state import get_session, register_page
from .utils import ensure_artifacts_dir, now_ms, step_log


def find_searchbox(page: Any, site: str, timeout_ms: int) -> Tuple[Any, List[Dict[str, Any]]]:
    attempts: List[Dict[str, Any]] = []
    per_try_timeout = max(800, min(int(timeout_ms), 1200))
    normalized_site = (site or "").lower()
    candidates: List[Tuple[str, str, Dict[str, Any]]] = []
    if normalized_site == "baidu":
        candidates.extend([
            ("css", "#kw", {"strategy": "baidu_css_kw"}),
            ("css", "input[name='wd']", {"strategy": "baidu_css_name_wd"}),
            ("css", "input#kw", {"strategy": "baidu_css_input_kw"}),
        ])
    candidates.extend([
        ("role", "", {"strategy": "role_searchbox", "role": "searchbox", "name": None}),
        ("css", "input[type='search']", {"strategy": "css_type_search"}),
        ("css", "input[placeholder*='搜索']", {"strategy": "css_placeholder_搜索"}),
        ("css", "input[aria-label*='搜索']", {"strategy": "css_aria_搜索"}),
        ("css", "input[title*='搜索']", {"strategy": "css_title_搜索"}),
        ("css", "input[type='text']", {"strategy": "css_type_text"}),
    ])
    last_error = None
    for selector_type, selector, meta in candidates:
        started = now_ms()
        try:
            locator = page.get_by_role(meta["role"], name=meta.get("name")) if selector_type == "role" else build_locator(page, selector_type=selector_type, selector=selector)
            locator.first.wait_for(state="attached", timeout=per_try_timeout)
            locator.first.wait_for(state="visible", timeout=per_try_timeout)
            try:
                locator.first.wait_for(state="enabled", timeout=min(per_try_timeout, 800))
            except Exception:
                pass
            attempts.append({"ok": True, "selector_type": selector_type, "selector": selector, **meta, "elapsed_ms": now_ms() - started})
            return locator.first, attempts
        except Exception as exc:
            last_error = exc
            attempts.append({"ok": False, "selector_type": selector_type, "selector": selector, **meta, "elapsed_ms": now_ms() - started, "error": str(exc)})
    raise RuntimeError(f"searchbox_not_found: site={site}, last_error={last_error}")


def read_input_value(locator: Any, timeout_ms: int) -> Optional[str]:
    try:
        value = locator.input_value(timeout=timeout_ms)
        if isinstance(value, str):
            return value
    except Exception:
        pass
    try:
        value = locator.evaluate("el => el.value")
        if isinstance(value, str):
            return value
    except Exception:
        pass
    return None


def verify_results_contains(page: Any, query: str, timeout_ms: int) -> Dict[str, Any]:
    query = (query or "").strip()
    if not query:
        return {"ok": False, "reason": "empty_query"}
    try:
        page.wait_for_function("() => document && document.body && document.body.innerText && document.body.innerText.length > 0", timeout=min(timeout_ms, 1200))
    except Exception:
        pass
    try:
        text = page.inner_text("body", timeout=min(timeout_ms, 1200))
    except Exception as exc:
        return {"ok": False, "reason": "extract_failed", "error": str(exc)}
    flattened = re.sub(r"\s+", " ", text or " ")
    hit = query in flattened
    snippet = flattened[:800] + ("..." if len(flattened) > 800 else "")
    return {
        "ok": hit,
        "hit": hit,
        "query": query,
        "evidence": "dom_text_contains" if hit else "dom_text_not_contains",
        "snippet": snippet,
    }


def open_and_search(
    session_id: str,
    site: str,
    search_query: str,
    headless: Optional[bool] = None,
    timeout_ms: Optional[int] = None,
    retries: Optional[int] = None,
    verify: bool = True,
    trace: Optional[bool] = None,
    trace_on_failure: Optional[bool] = None,
    home_url: Optional[str] = None,
    start_url: Optional[str] = None,
) -> Dict[str, Any]:
    session = get_session(session_id)
    timeout_ms = int(cfg_get("timeout_ms", 30000) if timeout_ms is None else timeout_ms)
    retries = int(cfg_get("task_retries", cfg_get("retries", 1)) if retries is None else retries)
    trace = bool(cfg_get("trace", False) if trace is None else trace)
    trace_on_failure = bool(cfg_get("trace_on_failure", True) if trace_on_failure is None else trace_on_failure)

    page = session.context.new_page()
    page_id = register_page(session_id, page)
    artifacts: List[str] = []
    logs: List[Dict[str, Any]] = []
    trace_started = maybe_start_trace(session.context, enabled=trace)
    trace_path = os.path.join(ensure_artifacts_dir(), f"trace_{uuid.uuid4().hex[:10]}.zip")
    home = start_url or home_url or site_home(site)

    def build_failure(error: Exception, *, final_url: Optional[str] = None, verification: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        try:
            screenshot = page_screenshot(page_id, full_page=True)
            if screenshot.get("path"):
                artifacts.append(screenshot["path"])
        except Exception:
            pass
        dom_snippet = None
        try:
            extracted = page_extract(page_id, mode="text")
            dom_snippet = (extracted.get("content") or "")[:1200]
        except Exception:
            pass
        if trace_started and trace_on_failure:
            trace_file = maybe_stop_trace(session.context, started=True, trace_path=trace_path)
            if trace_file:
                artifacts.append(trace_file)
        return {
            "ok": False,
            "page_id": page_id,
            "final_url": final_url,
            "verification": verification,
            "artifacts": artifacts,
            "dom_snippet": dom_snippet,
            "log": logs,
            "error": str(error),
        }

    max_attempts = max(1, retries) + 1
    last_error: Optional[Exception] = None
    for attempt in range(max_attempts):
        try:
            started = now_ms()
            page.goto(home, wait_until="domcontentloaded", timeout=min(timeout_ms, 5000))
            readiness = page_wait_ready(
                page,
                timeout_ms=timeout_ms,
                wait_networkidle=bool(cfg_get("wait_networkidle", True)),
                dom_stable=bool(cfg_get("wait_dom_stable", True)),
            )
            logs.append(step_log("goto_home", ok=True, started_ms=started, extra={"home": home, **readiness, "attempt": attempt}))

            started = now_ms()
            search_locator, locate_attempts = find_searchbox(page, site=site, timeout_ms=min(timeout_ms, 4000))
            logs.append(step_log("locate_searchbox", ok=True, started_ms=started, extra={"locate_attempts": locate_attempts}))

            started = now_ms()
            try:
                search_locator.click(timeout=min(timeout_ms, 1200))
            except Exception:
                pass
            try:
                search_locator.fill(search_query, timeout=min(timeout_ms, 1500))
            except Exception:
                search_locator.click(timeout=min(timeout_ms, 1200))
                page.keyboard.press("Control+A")
                page.keyboard.type(search_query)
            input_value = read_input_value(search_locator, timeout_ms=min(timeout_ms, 800))
            typed_ok = input_value is None or search_query in (input_value or "")
            logs.append(step_log("type_query", ok=typed_ok, started_ms=started, extra={"input_value": input_value}))
            if not typed_ok:
                raise RuntimeError(f"input_verify_failed: input_value={input_value}")

            started = now_ms()
            submitted = False
            submit_attempts: List[Dict[str, Any]] = []
            if (site or "").lower() == "baidu":
                for selector in ["#su", "input#su", "input[value='百度一下']"]:
                    try:
                        button = page.locator(selector)
                        button.first.wait_for(state="visible", timeout=600)
                        button.first.click(timeout=600)
                        submitted = True
                        submit_attempts.append({"ok": True, "method": "click", "selector": selector})
                        break
                    except Exception as exc:
                        submit_attempts.append({"ok": False, "method": "click", "selector": selector, "error": str(exc)})
            if not submitted:
                try:
                    page.keyboard.press("Enter")
                    submitted = True
                    submit_attempts.append({"ok": True, "method": "keyboard_enter", "keys": "Enter"})
                except Exception as exc:
                    submit_attempts.append({"ok": False, "method": "keyboard_enter", "keys": "Enter", "error": str(exc)})
            try:
                page.wait_for_load_state("domcontentloaded", timeout=min(timeout_ms, 1500))
            except Exception:
                pass
            page_wait_ready(
                page,
                timeout_ms=min(timeout_ms, 2500),
                wait_networkidle=bool(cfg_get("wait_networkidle", True)),
                dom_stable=bool(cfg_get("wait_dom_stable", True)),
            )
            logs.append(step_log("submit", ok=submitted, started_ms=started, extra={"submit_attempts": submit_attempts, "submit": submit_attempts[-1] if submit_attempts else None}))
            if not submitted:
                raise RuntimeError("submit_failed")

            verification = None
            if verify:
                started = now_ms()
                verification = verify_results_contains(page, search_query, timeout_ms=min(timeout_ms, 2000))
                logs.append(step_log("verify", ok=bool(verification.get("ok")), started_ms=started, extra={"verification": verification}))
                if not verification.get("ok"):
                    raise RuntimeError("result_verify_failed: result page does not contain expected keywords")

            if trace_started and trace:
                trace_file = maybe_stop_trace(session.context, started=True, trace_path=trace_path)
                if trace_file:
                    artifacts.append(trace_file)
            try:
                final_url = page.url
            except Exception:
                final_url = None
            return {"ok": True, "page_id": page_id, "final_url": final_url, "verification": verification, "artifacts": artifacts, "log": logs}
        except Exception as exc:
            last_error = exc
            try:
                page.reload(wait_until="domcontentloaded", timeout=min(timeout_ms, 2000))
                logs.append({"step": "recovery_reload", "ok": True, "attempt": attempt})
            except Exception as reload_exc:
                logs.append({"step": "recovery_reload", "ok": False, "attempt": attempt, "error": str(reload_exc)})
            if attempt < max_attempts - 1:
                time.sleep(min(800, 300 * (2 ** attempt)) / 1000.0)
                continue
            try:
                final_url = page.url
            except Exception:
                final_url = None
            try:
                verification = verify_results_contains(page, search_query, timeout_ms=min(timeout_ms, 1000))
            except Exception:
                verification = None
            return build_failure(last_error, final_url=final_url, verification=verification)
    return build_failure(last_error or RuntimeError("unknown_failure"))


def search_from_instruction(
    instruction: str,
    default_site: Optional[str] = None,
    headless: Optional[bool] = None,
    timeout_ms: Optional[int] = None,
    retries: Optional[int] = None,
    verify: bool = True,
    trace: Optional[bool] = None,
) -> Dict[str, Any]:
    intent = parse_search_intent(instruction, default_site=default_site)
    if not intent.get("ok"):
        return {"ok": False, "intent": intent, "error": "intent_parse_failed"}
    session = browser_launch(headless=headless)
    session_id = session["session_id"]
    try:
        result = open_and_search(
            session_id=session_id,
            site=intent["site"],
            search_query=intent["search_query"],
            headless=headless,
            timeout_ms=timeout_ms,
            retries=retries,
            verify=verify,
            trace=trace,
            home_url=None,
            start_url=None,
        )
        result["intent"] = intent
        return result
    finally:
        try:
            browser_close(session_id)
        except Exception:
            pass
