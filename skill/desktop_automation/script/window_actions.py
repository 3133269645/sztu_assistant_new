# -*- coding: utf-8 -*-
"""High-level minimization and window-control actions for desktop automation."""

from __future__ import annotations

import time
from typing import Any

from .app_control import _list_windows_raw, _match_window, _window_to_payload, focus_window
from .models import Bounds
from .mouse_keyboard import keyboard_hotkey, mouse_click
from .safety import fail, ok
from .window_perception import analyze_desktop_scene

try:
    import win32con
    import win32gui
except Exception:  # pragma: no cover
    win32con = None
    win32gui = None


CONTROL_TO_SC = {
    "minimize": 0xF020,
    "maximize": 0xF030,
    "close": 0xF060,
}

TASKBAR_SHOW_DESKTOP_CLASSES = (
    "TrayShowDesktopButtonWClass",
    "TrayShowDesktopButtonWClass2",
    "ShowDesktopButton",
    "MSTaskSwWClass",
)

DESKTOP_SHELL_CLASSES = {"progman", "workerw", "shell_traywnd"}
DESKTOP_SHELL_TITLES = {"program manager"}


def _normalize_control(control: str) -> str:
    value = str(control or "minimize").strip().lower()
    if value not in CONTROL_TO_SC:
        raise ValueError("control must be one of minimize, maximize, close")
    return value


def _find_window(title: str | None = None, title_contains: str | None = None, process_name: str | None = None):
    del process_name
    return _match_window(title=title, title_contains=title_contains)


def _hwnd(window: Any) -> int | None:
    value = int(getattr(window, "_hWnd", 0) or 0)
    return value or None


def _window_bounds(window: Any) -> Bounds:
    return Bounds(int(window.left), int(window.top), int(window.width), int(window.height))


def _post_message_control(hwnd: int, control: str) -> bool:
    if not win32gui or not win32con:
        return False
    try:
        win32gui.PostMessage(hwnd, win32con.WM_SYSCOMMAND, CONTROL_TO_SC[control], 0)
        return True
    except Exception:
        return False


def _window_class_name(hwnd: int | None) -> str:
    if not hwnd or not win32gui:
        return ""
    try:
        return str(win32gui.GetClassName(hwnd) or "")
    except Exception:
        return ""


def _window_title(window: Any) -> str:
    return str(getattr(window, "title", "") or "")


def _window_state(window: Any) -> dict[str, Any]:
    hwnd = _hwnd(window)
    return {
        "title": _window_title(window),
        "hwnd": hwnd,
        "class_name": _window_class_name(hwnd),
        "is_minimized": bool(getattr(window, "isMinimized", False)),
        "is_active": bool(getattr(window, "isActive", False)),
        "bounds": _window_bounds(window).to_dict(),
    }


def _is_desktop_shell_window_data(title: str | None, class_name: str | None) -> bool:
    normalized_title = str(title or "").strip().lower()
    normalized_class = str(class_name or "").strip().lower()
    if normalized_class in DESKTOP_SHELL_CLASSES:
        return True
    return normalized_title in DESKTOP_SHELL_TITLES and normalized_class in {"", *DESKTOP_SHELL_CLASSES}


def _is_minimizable_application_window(window: Any) -> bool:
    title = _window_title(window).strip()
    if not title:
        return False
    if bool(getattr(window, "isMinimized", False)):
        return False
    bounds = _window_bounds(window)
    if bounds.width <= 0 or bounds.height <= 0:
        return False
    return not _is_desktop_shell_window_data(title, _window_class_name(_hwnd(window)))


def _verify_control_applied(hwnd: int | None, control: str, before_bounds: Bounds | None = None, wait_ms: int = 1200) -> dict[str, Any]:
    deadline = time.time() + max(wait_ms, 100) / 1000.0
    last_scene: dict[str, Any] | None = None
    while time.time() < deadline:
        if hwnd and win32gui:
            try:
                exists = win32gui.IsWindow(hwnd)
            except Exception:
                exists = False
            if control == "close" and not exists:
                return {"ok": True, "verification": "window_closed"}
            if exists:
                try:
                    if control == "minimize" and win32gui.IsIconic(hwnd):
                        return {"ok": True, "verification": "window_api_iconic"}
                    if control == "maximize" and win32gui.IsZoomed(hwnd):
                        return {"ok": True, "verification": "window_api_zoomed"}
                except Exception:
                    pass
        scene = analyze_desktop_scene(include_candidates=False)
        last_scene = scene if scene.get("ok") else last_scene
        if control == "minimize" and scene.get("ok"):
            active = scene.get("active_window")
            foreground_hwnd = scene.get("foreground_hwnd")
            if not active:
                return {"ok": True, "verification": "no_active_window_after_click"}
            active_hwnd = active.get("hwnd")
            active_bounds = active.get("bounds") or {}
            if hwnd and active_hwnd and int(active_hwnd) != int(hwnd) and foreground_hwnd and int(foreground_hwnd) != int(hwnd):
                return {"ok": True, "verification": "foreground_switched"}
            if hwnd and foreground_hwnd and int(foreground_hwnd) != int(hwnd):
                return {"ok": True, "verification": "foreground_changed"}
            if before_bounds is not None and int(active_bounds.get("height", 0) or 0) < int(before_bounds.height * 0.8):
                return {"ok": True, "verification": "scene_window_changed"}
        time.sleep(0.1)
    if control == "minimize" and hwnd and last_scene and last_scene.get("active_window"):
        active = last_scene.get("active_window") or {}
        if active.get("hwnd") and int(active.get("hwnd")) != int(hwnd):
            return {"ok": True, "verification": "active_window_replaced"}
    return {"ok": False, "verification": "timeout", "last_scene": last_scene}


def _verify_desktop_visible(wait_ms: int = 1500) -> dict[str, Any]:
    deadline = time.time() + max(wait_ms, 100) / 1000.0
    last_scene: dict[str, Any] | None = None
    while time.time() < deadline:
        scene = analyze_desktop_scene(include_candidates=False)
        last_scene = scene
        if scene.get("ok"):
            active = scene.get("active_window")
            if not active:
                return {"ok": True, "verification": "no_active_window", "scene": scene}
            if active.get("is_minimized"):
                return {"ok": True, "verification": "active_window_minimized", "scene": scene}
            if _is_desktop_shell_window_data(active.get("title"), active.get("class_name")):
                return {"ok": True, "verification": "desktop_shell_active", "scene": scene}
        time.sleep(0.1)
    return {"ok": False, "verification": "timeout", "scene": last_scene}


def _taskbar_show_desktop_candidates() -> list[int]:
    if not win32gui:
        return []
    shell = win32gui.FindWindow("Shell_TrayWnd", None)
    if not shell:
        return []
    candidates: list[int] = []
    for class_name in TASKBAR_SHOW_DESKTOP_CLASSES:
        child = 0
        while True:
            child = win32gui.FindWindowEx(shell, child, class_name, None)
            if not child:
                break
            candidates.append(child)
    return candidates


def _try_taskbar_show_desktop(verify: bool = True) -> dict[str, Any]:
    if not win32gui or not win32con:
        return {"ok": False, "reason": "win32_api_unavailable", "attempt": "taskbar_button"}
    candidates = _taskbar_show_desktop_candidates()
    if not candidates:
        return {"ok": False, "reason": "taskbar_show_desktop_button_not_found", "attempt": "taskbar_button"}
    errors: list[str] = []
    for hwnd in candidates:
        try:
            win32gui.PostMessage(hwnd, win32con.BM_CLICK, 0, 0)
            if not verify:
                return {"ok": True, "attempt": "taskbar_button", "verification": "skipped", "button_hwnd": hwnd}
            verification = _verify_desktop_visible()
            if verification.get("ok"):
                return {
                    "ok": True,
                    "attempt": "taskbar_button",
                    "verification": verification.get("verification"),
                    "button_hwnd": hwnd,
                }
            errors.append(f"hwnd_{hwnd}:{verification.get('verification')}")
        except Exception as exc:
            errors.append(f"hwnd_{hwnd}:{exc}")
    return {"ok": False, "reason": "taskbar_button_unverified", "attempt": "taskbar_button", "errors": errors}


def _resolve_target_window(title: str | None = None, title_contains: str | None = None, process_name: str | None = None, prefer_foreground: bool = False):
    target = _find_window(title=title, title_contains=title_contains, process_name=process_name)
    if target is not None and not prefer_foreground:
        return target
    windows = _list_windows_raw()
    foreground_hwnd = None
    if win32gui:
        try:
            foreground_hwnd = int(win32gui.GetForegroundWindow() or 0) or None
        except Exception:
            foreground_hwnd = None
    if foreground_hwnd:
        for window in windows:
            if _hwnd(window) == foreground_hwnd:
                title_text = _window_title(window).strip()
                if title or title_contains:
                    exact_ok = not title or title_text == str(title)
                    partial_ok = not title_contains or str(title_contains).lower() in title_text.lower()
                    if exact_ok and partial_ok:
                        return window
                elif prefer_foreground or title_text:
                    return window
    if target is not None:
        return target
    if prefer_foreground:
        return next((window for window in windows if getattr(window, "isActive", False)), None)
    return None


def _find_last_active_application_window() -> Any | None:
    for window in _enumerate_minimizable_windows():
        return window
    return None


def _resolve_current_minimizable_window() -> tuple[Any | None, str | None]:
    foreground_target = _resolve_target_window(prefer_foreground=True)
    if foreground_target is not None:
        if _is_minimizable_application_window(foreground_target):
            return foreground_target, None
        if _is_desktop_shell_window_data(_window_title(foreground_target), _window_class_name(_hwnd(foreground_target))):
            fallback = _find_last_active_application_window()
            if fallback is not None:
                return fallback, "foreground_is_desktop_shell"
            return None, "foreground_is_desktop_shell"
        return None, "foreground_window_not_minimizable"
    fallback = _find_last_active_application_window()
    if fallback is not None:
        return fallback, "foreground_window_missing"
    return None, "no_minimizable_application_window"


def _visual_control_region_for_window(window: Any, control: str) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    title = _window_title(window)
    hwnd = _hwnd(window)
    scene = analyze_desktop_scene(target_window=title or None, include_candidates=False)
    active = scene.get("active_window") if scene.get("ok") else None
    if active and hwnd and active.get("hwnd") and int(active.get("hwnd")) != int(hwnd):
        active = None
    if not active:
        try:
            active = _window_to_payload(window)
        except Exception:
            active = None
    if not active:
        return scene, None
    controls = (active.get("window_controls") or {}).get(control)
    return scene, controls


def _attempt_visual_control_click(window: Any, control: str, retry_count: int = 2, verify: bool = True, refocus_between_attempts: bool = True) -> dict[str, Any]:
    hwnd = _hwnd(window)
    before_bounds = _window_bounds(window)
    scene, controls = _visual_control_region_for_window(window, control)
    if not controls:
        return {"ok": False, "reason": "control_region_unavailable", "scene": scene}
    attempts = max(int(retry_count), 1)
    errors: list[str] = []
    for attempt in range(1, attempts + 1):
        if attempt > 1 and refocus_between_attempts:
            try:
                focus_window(title=_window_title(window), timeout_ms=1000)
            except Exception:
                pass
            time.sleep(0.12)
            scene, controls = _visual_control_region_for_window(window, control)
            if not controls:
                errors.append(f"attempt_{attempt}: control_region_unavailable")
                continue
        center = controls.get("center") or {}
        click_result = mouse_click(x=center.get("x"), y=center.get("y"), button="left", click_count=1, prefer_coordinates=True)
        if not click_result.get("ok"):
            errors.append(click_result.get("message") or f"attempt_{attempt}: click_failed")
            continue
        verification = _verify_control_applied(hwnd, control, before_bounds=before_bounds) if verify else {"ok": True, "verification": "skipped"}
        if verification.get("ok"):
            return {
                "ok": True,
                "strategy": "visual_control_region_click",
                "verification": verification.get("verification"),
                "attempt": attempt,
                "scene": scene,
                "click_result": click_result,
            }
        errors.append(f"attempt_{attempt}: {verification.get('verification') or 'verification_failed'}")
    return {"ok": False, "strategy": "visual_control_region_click", "scene": scene, "errors": errors}


def _enumerate_minimizable_windows() -> list[Any]:
    windows = _list_windows_raw()
    result: list[Any] = []
    for window in windows:
        if not _is_minimizable_application_window(window):
            continue
        result.append(window)
    result.sort(key=lambda item: (not bool(getattr(item, "isActive", False)), -int(getattr(item, "width", 0) or 0) * int(getattr(item, "height", 0) or 0)))
    return result


def _verify_minimize_batch(minimized: list[dict[str, Any]]) -> dict[str, Any]:
    if not minimized:
        return {"ok": False, "verification": "none_minimized"}
    if win32gui:
        all_minimized = True
        for item in minimized:
            hwnd = int(item.get("hwnd") or 0)
            if not hwnd:
                continue
            try:
                if win32gui.IsWindow(hwnd) and not win32gui.IsIconic(hwnd):
                    all_minimized = False
                    break
            except Exception:
                all_minimized = False
                break
        if all_minimized:
            return {"ok": True, "verification": "all_targets_minimized"}
    desktop_check = _verify_desktop_visible(wait_ms=1800)
    if desktop_check.get("ok"):
        verification = desktop_check.get("verification")
        if verification == "timeout":
            verification = "foreground_cleared"
        return {"ok": True, "verification": verification}
    return {"ok": False, "verification": desktop_check.get("verification")}


def _try_enumerate_and_minimize(verify: bool = True) -> dict[str, Any]:
    windows = _enumerate_minimizable_windows()
    if not windows:
        return {"ok": True, "attempt": "enumerate_and_minimize", "verification": "no_windows_to_minimize", "minimized": []}
    minimized: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    for window in windows:
        state = _window_state(window)
        hwnd = state.get("hwnd")
        if not hwnd:
            failures.append({"title": state.get("title"), "reason": "missing_hwnd"})
            continue
        window_result: dict[str, Any] | None = None
        if _post_message_control(hwnd, "minimize"):
            verification = _verify_control_applied(hwnd, "minimize", before_bounds=_window_bounds(window), wait_ms=800)
            if verification.get("ok"):
                window_result = {"title": state.get("title"), "hwnd": hwnd, "strategy": "window_api_syscommand", "verification": verification.get("verification")}
            else:
                failures.append({"title": state.get("title"), "reason": verification.get("verification"), "strategy": "window_api_syscommand"})
        else:
            failures.append({"title": state.get("title"), "reason": "syscommand_failed", "strategy": "window_api_syscommand"})
        if window_result is None:
            visual = _attempt_visual_control_click(window, "minimize", retry_count=2, verify=verify, refocus_between_attempts=True)
            if visual.get("ok"):
                window_result = {"title": state.get("title"), "hwnd": hwnd, "strategy": visual.get("strategy"), "verification": visual.get("verification")}
            else:
                failures.append({"title": state.get("title"), "reason": ";".join(visual.get("errors") or [visual.get("reason") or "visual_fallback_failed"]), "strategy": visual.get("strategy") or "visual_control_region_click"})
        if window_result is not None:
            minimized.append(window_result)
    if verify:
        batch_verification = _verify_minimize_batch(minimized)
        if batch_verification.get("ok"):
            return {
                "ok": True,
                "attempt": "enumerate_and_minimize",
                "verification": batch_verification.get("verification"),
                "minimized": minimized,
                "failures": failures,
            }
        if minimized:
            return {
                "ok": True,
                "attempt": "enumerate_and_minimize",
                "verification": "partial_minimize_only",
                "verification_detail": batch_verification.get("verification"),
                "minimized": minimized,
                "failures": failures,
                "partial": True,
            }
    if minimized and not verify:
        return {"ok": True, "attempt": "enumerate_and_minimize", "verification": "skipped", "minimized": minimized, "failures": failures}
    return {
        "ok": False,
        "attempt": "enumerate_and_minimize",
        "reason": "desktop_not_verified",
        "verification": "desktop_not_verified",
        "minimized": minimized,
        "failures": failures,
    }


def click_window_control(
    control: str = "minimize",
    title: str | None = None,
    title_contains: str | None = None,
    process_name: str | None = None,
    retry_count: int = 2,
    verify: bool = True,
) -> dict[str, Any]:
    try:
        normalized = _normalize_control(control)
        focus_result = focus_window(title=title, title_contains=title_contains, process_name=process_name, timeout_ms=1500)
        target = _resolve_target_window(title=title, title_contains=title_contains, process_name=process_name, prefer_foreground=not (title or title_contains or process_name))
        if target is None:
            return fail("No matching window was found for window control click.", control=normalized, title=title, title_contains=title_contains)
        hwnd = _hwnd(target)
        before = _window_state(target)
        before_bounds = _window_bounds(target)

        if hwnd and _post_message_control(hwnd, normalized):
            verification = _verify_control_applied(hwnd, normalized, before_bounds=before_bounds) if verify else {"ok": True, "verification": "skipped"}
            if verification.get("ok"):
                return ok(
                    "Window control executed.",
                    control=normalized,
                    strategy="window_api_syscommand",
                    verification=verification.get("verification"),
                    focus_result=focus_result,
                    window=before,
                )

        visual_result = _attempt_visual_control_click(target, normalized, retry_count=retry_count, verify=verify, refocus_between_attempts=True)
        if visual_result.get("ok"):
            return ok(
                "Window control executed.",
                control=normalized,
                strategy=visual_result.get("strategy"),
                verification=visual_result.get("verification"),
                attempt=visual_result.get("attempt"),
                focus_result=focus_result,
                scene=visual_result.get("scene"),
                click_result=visual_result.get("click_result"),
                window=before,
            )

        if normalized == "minimize" and title:
            try:
                refocus_result = focus_window(title=title, timeout_ms=1500)
            except Exception:
                refocus_result = {"ok": False, "message": "refocus_failed"}
            retry_target = _resolve_target_window(title=title, title_contains=title_contains, process_name=process_name, prefer_foreground=True)
            if retry_target is not None and _hwnd(retry_target):
                retry_hwnd = _hwnd(retry_target)
                if retry_hwnd and _post_message_control(retry_hwnd, normalized):
                    verification = _verify_control_applied(retry_hwnd, normalized, before_bounds=_window_bounds(retry_target), wait_ms=1200) if verify else {"ok": True, "verification": "skipped"}
                    if verification.get("ok"):
                        return ok(
                            "Window control executed.",
                            control=normalized,
                            strategy="refocus_then_syscommand",
                            verification=verification.get("verification"),
                            focus_result=focus_result,
                            refocus_result=refocus_result,
                            window=before,
                        )

        return fail(
            "Window control could not be verified.",
            control=normalized,
            strategy=visual_result.get("strategy") or "visual_control_region_click",
            errors=visual_result.get("errors"),
            focus_result=focus_result,
            scene=visual_result.get("scene"),
            window=before,
        )
    except Exception as exc:
        return fail("Failed to click window control.", error=str(exc), control=control, title=title, title_contains=title_contains)


def minimize_current_window(retry_count: int = 2, verify: bool = True) -> dict[str, Any]:
    try:
        target, resolution_reason = _resolve_current_minimizable_window()
        if target is None:
            scene = analyze_desktop_scene(include_candidates=False)
            return fail(
                "No foreground application window is available to minimize.",
                target_rejected_reason=resolution_reason or "no_minimizable_application_window",
                scene=scene,
            )
        result = click_window_control(control="minimize", title=_window_title(target), retry_count=retry_count, verify=verify)
        if resolution_reason and result.get("ok"):
            result["target_resolution"] = resolution_reason
        elif resolution_reason:
            result["target_resolution"] = resolution_reason
        return result
    except Exception as exc:
        return fail("Failed to minimize current window.", error=str(exc))


def minimize_window(title: str | None = None, title_contains: str | None = None, process_name: str | None = None, retry_count: int = 2, verify: bool = True) -> dict[str, Any]:
    return click_window_control(
        control="minimize",
        title=title,
        title_contains=title_contains,
        process_name=process_name,
        retry_count=retry_count,
        verify=verify,
    )


def show_desktop(verify: bool = True) -> dict[str, Any]:
    try:
        attempts: list[dict[str, Any]] = []

        hotkey = keyboard_hotkey(["win", "d"])
        hotkey_attempt = {"attempt": "hotkey_win_d", "ok": bool(hotkey.get("ok")), "result": hotkey}
        if hotkey.get("ok"):
            if not verify:
                hotkey_attempt["verification"] = "skipped"
                attempts.append(hotkey_attempt)
                return ok("Desktop shown.", strategy="hotkey_win_d", hotkey_result=hotkey, verification="skipped", attempts=attempts)
            verification = _verify_desktop_visible()
            hotkey_attempt["verification"] = verification.get("verification")
            attempts.append(hotkey_attempt)
            if verification.get("ok"):
                return ok("Desktop shown.", strategy="hotkey_win_d", hotkey_result=hotkey, verification=verification.get("verification"), attempts=attempts)
        else:
            hotkey_attempt["reason"] = hotkey.get("message") or hotkey.get("error") or "hotkey_failed"
            attempts.append(hotkey_attempt)

        taskbar_attempt = _try_taskbar_show_desktop(verify=verify)
        attempts.append(taskbar_attempt)
        if taskbar_attempt.get("ok"):
            return ok(
                "Desktop shown.",
                strategy="taskbar_button",
                verification=taskbar_attempt.get("verification"),
                hotkey_result=hotkey,
                attempts=attempts,
            )

        enumerate_attempt = _try_enumerate_and_minimize(verify=verify)
        attempts.append(enumerate_attempt)
        if enumerate_attempt.get("ok"):
            return ok(
                "Desktop shown.",
                strategy="enumerate_and_minimize",
                verification=enumerate_attempt.get("verification"),
                verification_detail=enumerate_attempt.get("verification_detail"),
                hotkey_result=hotkey,
                attempts=attempts,
                minimized=enumerate_attempt.get("minimized"),
                partial=enumerate_attempt.get("partial", False),
            )

        return fail("Failed to show desktop.", hotkey_result=hotkey, attempts=attempts)
    except Exception as exc:
        return fail("Failed to show desktop.", error=str(exc))
