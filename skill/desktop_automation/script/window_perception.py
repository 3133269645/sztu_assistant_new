# -*- coding: utf-8 -*-
"""Desktop and window perception helpers for desktop automation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from PIL import ImageGrab

from .app_control import _list_windows_raw, _match_window, _window_to_payload
from .models import Bounds
from .safety import fail, ok

try:
    import win32api
    import win32con
    import win32gui
except Exception:  # pragma: no cover
    win32api = None
    win32con = None
    win32gui = None


@dataclass
class SceneRegions:
    screen: Bounds
    taskbar: Bounds | None
    desktop_visible: Bounds

    def to_dict(self) -> dict[str, Any]:
        return {
            "screen": self.screen.to_dict(),
            "taskbar": self.taskbar.to_dict() if self.taskbar else None,
            "desktop_visible": self.desktop_visible.to_dict(),
        }


CONTROL_ORDER = ("minimize", "maximize", "close")



def _get_screen_bounds() -> Bounds:
    image = ImageGrab.grab()
    width, height = image.size
    return Bounds(0, 0, int(width), int(height))



def _get_taskbar_bounds(screen: Bounds) -> Bounds | None:
    if not win32gui:
        return None
    hwnd = win32gui.FindWindow("Shell_TrayWnd", None)
    if not hwnd:
        return None
    left, top, right, bottom = win32gui.GetWindowRect(hwnd)
    width = max(int(right - left), 1)
    height = max(int(bottom - top), 1)
    if width <= 0 or height <= 0:
        return None
    return Bounds(int(left), int(top), width, height)



def _desktop_visible_bounds(screen: Bounds, taskbar: Bounds | None) -> Bounds:
    if not taskbar:
        return screen
    if taskbar.width >= int(screen.width * 0.7):
        if taskbar.top <= screen.top + 8:
            return Bounds(screen.left, taskbar.bottom, screen.width, max(screen.height - taskbar.height, 1))
        return Bounds(screen.left, screen.top, screen.width, max(taskbar.top - screen.top, 1))
    if taskbar.left <= screen.left + 8:
        return Bounds(taskbar.right, screen.top, max(screen.width - taskbar.width, 1), screen.height)
    return Bounds(screen.left, screen.top, max(taskbar.left - screen.left, 1), screen.height)



def _get_foreground_hwnd() -> int | None:
    if not win32gui:
        return None
    try:
        hwnd = win32gui.GetForegroundWindow()
        return int(hwnd) if hwnd else None
    except Exception:
        return None



def _resolve_window(target: str | None = None, title: str | None = None, title_contains: str | None = None) -> Any | None:
    name = title or target
    fuzzy = title_contains or target
    return _match_window(title=name, title_contains=fuzzy)



def _is_cloaked(hwnd: int) -> bool:
    if not win32gui:
        return False
    try:
        return not win32gui.IsWindowVisible(hwnd)
    except Exception:
        return False



def _title_bar_height(bounds: Bounds) -> int:
    return max(28, min(64, int(bounds.height * 0.12)))



def _cluster_width(title_bar_height: int) -> int:
    return max(96, min(220, int(title_bar_height * 3.8)))



def _control_regions(bounds: Bounds) -> dict[str, dict[str, int]]:
    title_bar_h = _title_bar_height(bounds)
    cluster_w = min(_cluster_width(title_bar_h), max(bounds.width, 1))
    cluster_left = max(bounds.right - cluster_w, bounds.left)
    cluster = Bounds(cluster_left, bounds.top, max(bounds.right - cluster_left, 1), title_bar_h)
    slot_w = max(int(cluster.width / 3), 1)
    regions: dict[str, dict[str, int]] = {"cluster": cluster.to_dict()}
    for index, name in enumerate(CONTROL_ORDER):
        left = cluster.left + slot_w * index
        if index == 2:
            right = cluster.right
        else:
            right = min(cluster.left + slot_w * (index + 1), cluster.right)
        slot = Bounds(left, cluster.top, max(right - left, 1), cluster.height)
        regions[name] = {
            **slot.to_dict(),
            "center": {"x": int(slot.left + slot.width / 2), "y": int(slot.top + slot.height / 2)},
        }
    return regions



def _window_payload(window: Any) -> dict[str, Any]:
    payload = _window_to_payload(window)
    bounds = Bounds(
        int(payload["bounds"]["left"]),
        int(payload["bounds"]["top"]),
        int(payload["bounds"]["width"]),
        int(payload["bounds"]["height"]),
    )
    control_regions = _control_regions(bounds)
    hwnd = int(getattr(window, "_hWnd", 0) or 0)
    payload.update(
        {
            "hwnd": hwnd or None,
            "is_visible": not _is_cloaked(hwnd) if hwnd else True,
            "title_bar_region": Bounds(bounds.left, bounds.top, bounds.width, _title_bar_height(bounds)).to_dict(),
            "top_right_control_cluster": control_regions["cluster"],
            "window_controls": {key: value for key, value in control_regions.items() if key != "cluster"},
            "perception_source": "hybrid_window_api",
            "class_name": _window_class_name(hwnd),
        }
    )
    return payload



def _window_class_name(hwnd: int | None) -> str:
    if not hwnd or not win32gui:
        return ""
    try:
        return str(win32gui.GetClassName(hwnd) or "")
    except Exception:
        return ""



def _candidate_windows(limit: int = 10) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    for window in _list_windows_raw():
        try:
            item = _window_payload(window)
            item["candidate_type"] = "application"
            item["name"] = item.get("title")
            item["region_hint"] = "window"
            candidates.append(item)
        except Exception:
            continue
        if len(candidates) >= int(limit):
            break
    return candidates



def analyze_desktop_scene(target_window: str | None = None, include_candidates: bool = True, limit: int = 10) -> dict[str, Any]:
    try:
        screen = _get_screen_bounds()
        taskbar = _get_taskbar_bounds(screen)
        regions = SceneRegions(screen=screen, taskbar=taskbar, desktop_visible=_desktop_visible_bounds(screen, taskbar))
        foreground_hwnd = _get_foreground_hwnd()
        active = None
        if target_window:
            window = _resolve_window(target=target_window)
            if window is not None:
                active = _window_payload(window)
        if active is None:
            windows = _list_windows_raw()
            for window in windows:
                hwnd = int(getattr(window, "_hWnd", 0) or 0)
                if foreground_hwnd and hwnd == foreground_hwnd:
                    active = _window_payload(window)
                    break
            if active is None:
                for window in windows:
                    if not getattr(window, "isMinimized", False):
                        active = _window_payload(window)
                        break
        scene_elements = []
        if taskbar:
            scene_elements.append({"name": "taskbar", "candidate_type": "taskbar_item", "bounds": taskbar.to_dict(), "strategy": "scene_region"})
            scene_elements.append({"name": "system tray", "candidate_type": "system_tray", "bounds": {"left": taskbar.right - min(220, taskbar.width), "top": taskbar.top, "width": min(220, taskbar.width), "height": taskbar.height}, "strategy": "scene_region"})
            scene_elements.append({"name": "start menu", "candidate_type": "start_menu_item", "bounds": {"left": taskbar.left, "top": taskbar.top, "width": min(160, taskbar.width), "height": taskbar.height}, "strategy": "scene_region"})
        if active:
            scene_elements.append({"name": "title bar", "candidate_type": "window_chrome", "bounds": active.get("title_bar_region"), "strategy": "window_structure"})
            for control_name, control_region in (active.get("window_controls") or {}).items():
                scene_elements.append({"name": control_name, "candidate_type": "window_control", "bounds": control_region, "strategy": "window_structure"})
        payload = {
            "screen_size": {"width": screen.width, "height": screen.height},
            "regions": regions.to_dict(),
            "active_window": active,
            "foreground_hwnd": foreground_hwnd,
            "has_visible_desktop_region": bool(taskbar or (active and active["bounds"]["height"] < screen.height)),
            "scene_elements": scene_elements,
            "strategy_used": ["window_api", "screen_geometry"],
        }
        if include_candidates:
            payload["candidate_windows"] = _candidate_windows(limit=limit)
        return ok("Desktop scene analyzed.", **payload)
    except Exception as exc:
        return fail("Failed to analyze desktop scene.", error=str(exc))
