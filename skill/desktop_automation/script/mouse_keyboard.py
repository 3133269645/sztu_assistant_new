# -*- coding: utf-8 -*-
"""Mouse and keyboard actions for desktop automation."""

from __future__ import annotations

from typing import Any

from .platform_guard import ensure_windows
from .safety import (SafetyError, enforce_action_interval, ensure_button_allowed,
                     ensure_hotkeys_allowed, fail, ok, validate_coordinates)
from .screenshot import get_screen_size
from .vision_match import find_image

try:
    import pyautogui
except Exception:  # pragma: no cover
    pyautogui = None



def _require_backend():
    ensure_windows()
    if pyautogui is None:
        raise RuntimeError("PyAutoGUI is not installed.")
    pyautogui.FAILSAFE = True



def _screen_size_tuple() -> tuple[int, int]:
    info = get_screen_size()
    if not info.get("ok"):
        raise RuntimeError(info.get("message") or "Unable to read screen size.")
    return int(info["width"]), int(info["height"])



def _resolve_target(
    x: int | None = None,
    y: int | None = None,
    target_image: str | None = None,
    confidence: float | None = None,
    search_region: dict[str, Any] | None = None,
    prefer_coordinates: bool = True,
) -> tuple[int, int, str]:
    has_coordinates = x is not None and y is not None
    if prefer_coordinates and has_coordinates:
        screen_size = _screen_size_tuple()
        validate_coordinates(x, y, screen_size)
        return int(x), int(y), "coordinates"
    if target_image:
        match = find_image(target_image, confidence=confidence, search_region=search_region)
        if not match.get("ok") or not match.get("matched") or not match.get("center"):
            raise RuntimeError("Target image was not found on screen.")
        return int(match["center"]["x"]), int(match["center"]["y"]), "image_fallback"
    if has_coordinates:
        screen_size = _screen_size_tuple()
        validate_coordinates(x, y, screen_size)
        return int(x), int(y), "coordinates"
    raise SafetyError("Either coordinates or target_image is required for click/drag target resolution.")



def mouse_move(x: int, y: int, duration_ms: int | None = None) -> dict[str, Any]:
    try:
        _require_backend()
        screen_size = _screen_size_tuple()
        validate_coordinates(x, y, screen_size)
        enforce_action_interval()
        pyautogui.moveTo(int(x), int(y), duration=max((duration_ms or 200) / 1000.0, 0))
        return ok("Mouse moved.", x=int(x), y=int(y), duration_ms=duration_ms or 200, target_mode="coordinates")
    except SafetyError as exc:
        return fail(str(exc))
    except Exception as exc:
        return fail("Failed to move mouse.", error=str(exc))



def mouse_click(
    x: int | None = None,
    y: int | None = None,
    button: str = "left",
    click_count: int = 1,
    target_image: str | None = None,
    confidence: float | None = None,
    search_region: dict[str, Any] | None = None,
    move_before_click: bool = True,
    prefer_coordinates: bool = True,
) -> dict[str, Any]:
    try:
        _require_backend()
        ensure_button_allowed(button)
        target_x, target_y, target_mode = _resolve_target(
            x=x,
            y=y,
            target_image=target_image,
            confidence=confidence,
            search_region=search_region,
            prefer_coordinates=prefer_coordinates,
        )
        enforce_action_interval()
        if move_before_click:
            pyautogui.moveTo(target_x, target_y)
        pyautogui.click(target_x, target_y, clicks=int(click_count), button=str(button).lower())
        return ok(
            "Mouse click completed.",
            x=target_x,
            y=target_y,
            button=button,
            click_count=int(click_count),
            target_image=target_image,
            target_mode=target_mode,
            prefer_coordinates=prefer_coordinates,
        )
    except SafetyError as exc:
        return fail(str(exc))
    except Exception as exc:
        return fail("Failed to click mouse.", error=str(exc), button=button)



def mouse_drag(
    start_x: int | None = None,
    start_y: int | None = None,
    end_x: int | None = None,
    end_y: int | None = None,
    start_image: str | None = None,
    target_image: str | None = None,
    duration_ms: int | None = None,
    button: str = "left",
    prefer_coordinates: bool = True,
) -> dict[str, Any]:
    try:
        _require_backend()
        ensure_button_allowed(button)
        resolved_start_x, resolved_start_y, start_mode = _resolve_target(
            x=start_x,
            y=start_y,
            target_image=start_image,
            prefer_coordinates=prefer_coordinates,
        )
        resolved_end_x, resolved_end_y, end_mode = _resolve_target(
            x=end_x,
            y=end_y,
            target_image=target_image,
            prefer_coordinates=prefer_coordinates,
        )
        enforce_action_interval()
        pyautogui.moveTo(resolved_start_x, resolved_start_y)
        pyautogui.dragTo(resolved_end_x, resolved_end_y, duration=max((duration_ms or 300) / 1000.0, 0), button=str(button).lower())
        return ok(
            "Mouse drag completed.",
            start={"x": resolved_start_x, "y": resolved_start_y},
            end={"x": resolved_end_x, "y": resolved_end_y},
            button=button,
            start_mode=start_mode,
            end_mode=end_mode,
            prefer_coordinates=prefer_coordinates,
        )
    except SafetyError as exc:
        return fail(str(exc))
    except Exception as exc:
        return fail("Failed to drag mouse.", error=str(exc), button=button)



def keyboard_type(text: str, interval_ms: int | None = None, press_enter: bool = False) -> dict[str, Any]:
    try:
        _require_backend()
        enforce_action_interval()
        pyautogui.write(str(text), interval=max((interval_ms or 20) / 1000.0, 0))
        if press_enter:
            pyautogui.press("enter")
        return ok("Keyboard typing completed.", text=text, press_enter=press_enter)
    except Exception as exc:
        return fail("Failed to type text.", error=str(exc))



def keyboard_hotkey(keys: list[str]) -> dict[str, Any]:
    try:
        _require_backend()
        ensure_hotkeys_allowed(keys)
        enforce_action_interval()
        normalized = [str(key) for key in keys]
        pyautogui.hotkey(*normalized)
        return ok("Hotkey sent.", keys=normalized)
    except SafetyError as exc:
        return fail(str(exc), keys=keys)
    except Exception as exc:
        return fail("Failed to send hotkey.", error=str(exc), keys=keys)
