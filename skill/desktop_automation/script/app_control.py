# -*- coding: utf-8 -*-
"""Application/window control for desktop automation."""

from __future__ import annotations

import subprocess
import time
from typing import Any

from .models import Bounds
from .platform_guard import ensure_windows
from .safety import SafetyError, ensure_allowed_command, fail, ok
from .text_matching import disambiguate_candidates, rank_candidates

try:
    import pygetwindow as gw
except Exception:  # pragma: no cover
    gw = None

try:
    from pywinauto import Application
except Exception:  # pragma: no cover
    Application = None



def _window_to_payload(window: Any) -> dict[str, Any]:
    bounds = Bounds(int(window.left), int(window.top), int(window.width), int(window.height)).to_dict()
    return {
        "title": getattr(window, "title", "") or getattr(window, "_hWnd", ""),
        "bounds": bounds,
        "is_active": bool(getattr(window, "isActive", False)),
        "is_minimized": bool(getattr(window, "isMinimized", False)),
    }



def _list_windows_raw() -> list[Any]:
    ensure_windows()
    if gw is None:
        raise RuntimeError("PyGetWindow is not installed.")
    return [w for w in gw.getAllWindows() if getattr(w, "title", "")]



def _window_candidates() -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    for win in _list_windows_raw():
        payload = _window_to_payload(win)
        payload.update(
            {
                "name": payload.get("title"),
                "candidate_type": "application",
                "context_bonus": 0.03 if payload.get("is_active") else 0.0,
            }
        )
        candidates.append(payload)
    return candidates



def list_windows(title_contains: str | None = None, process_name: str | None = None, limit: int = 20) -> dict[str, Any]:
    try:
        del process_name
        candidates = _window_candidates()
        filtered = candidates
        if title_contains:
            filtered = rank_candidates(title_contains, candidates, limit=max(int(limit), 1))
        else:
            filtered = candidates[: max(int(limit), 1)]
        return ok(
            "Window list collected.",
            windows=filtered,
            count=len(filtered),
            platform="Windows",
            candidates=filtered,
            strategy_used=["window_api", "text_ranking" if title_contains else "window_api_only"],
        )
    except Exception as exc:
        return fail("Failed to list windows.", error=str(exc))



def _match_window(title: str | None = None, title_contains: str | None = None, process_name: str | None = None) -> Any | None:
    del process_name
    windows = _list_windows_raw()
    if not windows:
        return None
    if not title and not title_contains:
        return windows[0]
    ranking_target = title or title_contains
    payload_by_title = {str(getattr(win, "title", "") or ""): win for win in windows}
    ranked = rank_candidates(ranking_target, _window_candidates(), limit=max(len(windows), 1))
    resolution = disambiguate_candidates(ranked)
    matched = resolution.get("matched") or (resolution.get("candidates") or [None])[0]
    if not matched:
        return None
    return payload_by_title.get(str(matched.get("title") or matched.get("name") or ""))



def focus_window(title: str | None = None, title_contains: str | None = None, process_name: str | None = None, timeout_ms: int | None = None) -> dict[str, Any]:
    timeout_s = max((timeout_ms or 3000) / 1000.0, 0.1)
    deadline = time.time() + timeout_s
    candidates_debug: list[dict[str, Any]] = []
    try:
        ensure_windows()
        while time.time() < deadline:
            ranked = []
            target = title or title_contains
            if target:
                ranked = rank_candidates(target, _window_candidates(), limit=5)
                candidates_debug = ranked
            window = _match_window(title=title, title_contains=title_contains, process_name=process_name)
            if window is not None:
                if getattr(window, "isMinimized", False):
                    window.restore()
                window.activate()
                payload = _window_to_payload(window)
                return ok(
                    "Window focused.",
                    window_title=str(getattr(window, "title", "")),
                    bounds=payload["bounds"],
                    platform="Windows",
                    matched_target=payload,
                    candidates=candidates_debug,
                    match_reason=(candidates_debug[0].get("match_reason") if candidates_debug else ["first_available_window"]),
                    strategy_used=["window_api", "text_ranking" if target else "foreground_fallback"],
                )
            time.sleep(0.2)
        return fail(
            "No matching window was found.",
            title=title,
            title_contains=title_contains,
            process_name=process_name,
            candidates=candidates_debug,
            timeout_hit=True,
        )
    except Exception as exc:
        return fail("Failed to focus window.", error=str(exc), title=title, title_contains=title_contains, process_name=process_name, candidates=candidates_debug)



def launch_app(command: str, args: list[str] | None = None, cwd: str | None = None, wait_for_window: bool = True, window_title: str | None = None, timeout_ms: int | None = None) -> dict[str, Any]:
    try:
        ensure_windows()
        ensure_allowed_command(command)
        cmd = [command] + [str(item) for item in (args or [])]
        proc = subprocess.Popen(cmd, cwd=cwd or None)
        result = {
            "pid": proc.pid,
            "command": cmd,
            "window_found": False,
            "window_title": None,
            "platform": "Windows",
            "strategy_used": ["subprocess_launch"],
            "retry_count": 0,
            "timeout_hit": False,
        }
        if wait_for_window:
            timeout_s = max((timeout_ms or 8000) / 1000.0, 0.1)
            deadline = time.time() + timeout_s
            while time.time() < deadline:
                focus = focus_window(title=window_title, title_contains=window_title, timeout_ms=500)
                if focus.get("ok"):
                    result["window_found"] = True
                    result["window_title"] = focus.get("window_title")
                    result["matched_target"] = focus.get("matched_target")
                    result["candidates"] = focus.get("candidates")
                    result["match_reason"] = focus.get("match_reason")
                    result["verification"] = {"focused": True, "window_title": focus.get("window_title")}
                    result["strategy_used"].append("focus_window_verification")
                    break
                time.sleep(0.2)
            if not result["window_found"]:
                result["timeout_hit"] = True
                result["verification"] = {"focused": False, "window_title": None}
        return ok("Application launched.", **result)
    except SafetyError as exc:
        return fail(str(exc))
    except Exception as exc:
        return fail("Failed to launch application.", error=str(exc), command=command)
