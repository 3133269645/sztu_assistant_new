# -*- coding: utf-8 -*-
"""Retries and readiness waits."""

from __future__ import annotations

import time
from typing import Any, Callable, Dict, Optional

from .config_loader import cfg_get
from .utils import maybe_jitter, now_ms


Callback = Callable[[], Any]


def retry(operation: Callback, *, retries: int, backoff_ms: int) -> Any:
    last_error = None
    total = max(1, int(retries) + 1)
    for index in range(total):
        try:
            maybe_jitter()
            return operation()
        except Exception as exc:
            last_error = exc
            if index < total - 1:
                time.sleep(max(0, int(backoff_ms)) / 1000.0)
    raise last_error


def wait_dom_stable(page: Any, *, stable_rounds: int, interval_ms: int, timeout_ms: int) -> Dict[str, Any]:
    stable_rounds = max(2, int(stable_rounds))
    interval_ms = max(50, int(interval_ms))
    timeout_ms = max(200, int(timeout_ms))
    started = now_ms()
    last_length = None
    same_count = 0
    samples = 0
    while now_ms() - started <= timeout_ms:
        try:
            text = page.inner_text("body", timeout=min(1500, timeout_ms))
        except Exception:
            text = ""
        current_length = len(text or "")
        samples += 1
        if last_length is None:
            last_length = current_length
            same_count = 0
        elif current_length == last_length:
            same_count += 1
        else:
            last_length = current_length
            same_count = 0
        if same_count >= stable_rounds:
            return {"ok": True, "samples": samples, "stable_len": last_length, "elapsed_ms": now_ms() - started}
        time.sleep(interval_ms / 1000.0)
    return {"ok": False, "samples": samples, "last_len": last_length, "elapsed_ms": now_ms() - started}


def page_wait_ready(page: Any, *, timeout_ms: int, wait_networkidle: bool, dom_stable: bool) -> Dict[str, Any]:
    result: Dict[str, Any] = {"wait_networkidle": bool(wait_networkidle), "wait_dom_stable": bool(dom_stable)}
    if wait_networkidle:
        try:
            page.wait_for_load_state("networkidle", timeout=min(timeout_ms, 2500))
            result["networkidle_ok"] = True
        except Exception as exc:
            result["networkidle_ok"] = False
            result["networkidle_error"] = str(exc)
    if dom_stable:
        result["dom_stable"] = wait_dom_stable(
            page,
            stable_rounds=int(cfg_get("dom_stable.rounds", 3)),
            interval_ms=int(cfg_get("dom_stable.interval_ms", 250)),
            timeout_ms=int(cfg_get("dom_stable.timeout_ms", min(1800, timeout_ms))),
        )
    return result


def maybe_start_trace(context: Any, *, enabled: bool) -> bool:
    if not enabled:
        return False
    try:
        context.tracing.start(screenshots=True, snapshots=True, sources=False)
        return True
    except Exception:
        return False


def maybe_stop_trace(context: Any, *, started: bool, trace_path: str) -> Optional[str]:
    if not started:
        return None
    try:
        context.tracing.stop(path=trace_path)
        return trace_path
    except Exception:
        return None
