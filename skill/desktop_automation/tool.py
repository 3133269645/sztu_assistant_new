# -*- coding: utf-8 -*-
"""Thin entrypoint and tool registration for the desktop_automation Skill."""

from __future__ import annotations

from script.action_verifier import verify_window_target
from script.app_control import focus_window, launch_app, list_windows
from script.mouse_keyboard import keyboard_hotkey, keyboard_type, mouse_click, mouse_drag, mouse_move
from script.presets import open_browser, open_folder, open_wechat, register_skill
from script.screenshot import get_screen_size, take_screenshot
from script.target_resolution import open_or_focus_target, resolve_target
from script.vision_match import find_image
from script.window_actions import click_window_control, minimize_current_window, minimize_window, show_desktop
from script.window_perception import analyze_desktop_scene
from script.workflow import abort_workflow, run_workflow

SKILL_ID = "desktop_automation"

TOOLS = [
    {"type": "function", "function": {"name": "desktop_launch_app", "description": "Launch an allowed Windows desktop application and optionally wait for its window.", "parameters": {"type": "object", "properties": {"command": {"type": "string"}, "args": {"type": ["array", "null"], "items": {"type": "string"}}, "cwd": {"type": ["string", "null"]}, "wait_for_window": {"type": "boolean"}, "window_title": {"type": ["string", "null"]}, "timeout_ms": {"type": ["integer", "null"]}}, "required": ["command"]}}},
    {"type": "function", "function": {"name": "desktop_focus_window", "description": "Focus a visible Windows desktop window by exact, partial, alias, or fuzzy title matching.", "parameters": {"type": "object", "properties": {"title": {"type": ["string", "null"]}, "title_contains": {"type": ["string", "null"]}, "process_name": {"type": ["string", "null"]}, "timeout_ms": {"type": ["integer", "null"]}}}}},
    {"type": "function", "function": {"name": "desktop_list_windows", "description": "List visible Windows desktop windows with ranked title candidates to identify the target application.", "parameters": {"type": "object", "properties": {"title_contains": {"type": ["string", "null"]}, "process_name": {"type": ["string", "null"]}, "limit": {"type": "integer"}}}}},
    {"type": "function", "function": {"name": "desktop_analyze_desktop_scene", "description": "Analyze the Windows desktop layout, active window, taskbar, title bar, control cluster, and scene elements such as start area or system tray.", "parameters": {"type": "object", "properties": {"target_window": {"type": ["string", "null"]}, "include_candidates": {"type": "boolean"}, "limit": {"type": "integer"}}}}},
    {"type": "function", "function": {"name": "desktop_resolve_target", "description": "Resolve an application, file-like label, or visible desktop target by combining window candidates, scene analysis, OCR text, and fuzzy name ranking.", "parameters": {"type": "object", "properties": {"target_name": {"type": "string"}, "target_type": {"type": "string", "enum": ["any", "application", "file", "folder", "desktop_element"]}, "include_ocr": {"type": ["boolean", "null"]}, "limit": {"type": ["integer", "null"]}}, "required": ["target_name"]}}},
    {"type": "function", "function": {"name": "desktop_open_or_focus_target", "description": "Open or focus a named desktop target using identify-then-act-then-verify flow with launch fallback for common Windows apps.", "parameters": {"type": "object", "properties": {"target_name": {"type": "string"}, "target_type": {"type": "string", "enum": ["application", "file", "folder", "desktop_element"]}, "timeout_ms": {"type": ["integer", "null"]}, "allow_launch": {"type": "boolean"}}, "required": ["target_name"]}}},
    {"type": "function", "function": {"name": "desktop_verify_target", "description": "Verify whether a named application window became the intended foreground target within a short timeout.", "parameters": {"type": "object", "properties": {"target_name": {"type": "string"}, "timeout_ms": {"type": ["integer", "null"]}, "poll_interval_ms": {"type": ["integer", "null"]}}, "required": ["target_name"]}}},
    {"type": "function", "function": {"name": "desktop_click_window_control", "description": "Click or invoke the minimize, maximize, or close control of the current or named window with verification and fallback.", "parameters": {"type": "object", "properties": {"control": {"type": "string", "enum": ["minimize", "maximize", "close"]}, "title": {"type": ["string", "null"]}, "title_contains": {"type": ["string", "null"]}, "process_name": {"type": ["string", "null"]}, "retry_count": {"type": ["integer", "null"]}, "verify": {"type": "boolean"}}}}},
    {"type": "function", "function": {"name": "desktop_minimize_current_window", "description": "Robustly minimize the current foreground window using window API first and visual control-region fallback.", "parameters": {"type": "object", "properties": {"retry_count": {"type": ["integer", "null"]}, "verify": {"type": "boolean"}}}}},
    {"type": "function", "function": {"name": "desktop_minimize_window", "description": "Minimize a named or partially matched window with control-aware fallback and result verification.", "parameters": {"type": "object", "properties": {"title": {"type": ["string", "null"]}, "title_contains": {"type": ["string", "null"]}, "process_name": {"type": ["string", "null"]}, "retry_count": {"type": ["integer", "null"]}, "verify": {"type": "boolean"}}}}},
    {"type": "function", "function": {"name": "desktop_show_desktop", "description": "Show the Windows desktop by minimizing visible apps with a safe native strategy and optional verification.", "parameters": {"type": "object", "properties": {"verify": {"type": "boolean"}}}}},
    {"type": "function", "function": {"name": "desktop_mouse_move", "description": "Move the mouse cursor to Windows screen coordinates.", "parameters": {"type": "object", "properties": {"x": {"type": "integer"}, "y": {"type": "integer"}, "duration_ms": {"type": ["integer", "null"]}}, "required": ["x", "y"]}}},
    {"type": "function", "function": {"name": "desktop_mouse_click", "description": "Prefer clicking by coordinates; use target image matching only as a fallback when coordinates are unavailable or fallback is explicitly requested.", "parameters": {"type": "object", "properties": {"x": {"type": ["integer", "null"]}, "y": {"type": ["integer", "null"]}, "button": {"type": "string", "enum": ["left", "right", "middle"]}, "click_count": {"type": "integer"}, "target_image": {"type": ["string", "null"]}, "confidence": {"type": ["number", "null"]}, "search_region": {"type": ["object", "null"], "properties": {"x": {"type": "integer"}, "y": {"type": "integer"}, "width": {"type": "integer"}, "height": {"type": "integer"}}}, "move_before_click": {"type": "boolean"}, "prefer_coordinates": {"type": "boolean"}}}}},
    {"type": "function", "function": {"name": "desktop_mouse_drag", "description": "Prefer coordinate-based drag; use image matching only as a fallback for start/end target resolution.", "parameters": {"type": "object", "properties": {"start_x": {"type": ["integer", "null"]}, "start_y": {"type": ["integer", "null"]}, "end_x": {"type": ["integer", "null"]}, "end_y": {"type": ["integer", "null"]}, "start_image": {"type": ["string", "null"]}, "target_image": {"type": ["string", "null"]}, "duration_ms": {"type": ["integer", "null"]}, "button": {"type": "string", "enum": ["left", "right", "middle"]}, "prefer_coordinates": {"type": "boolean"}}}}},
    {"type": "function", "function": {"name": "desktop_keyboard_type", "description": "Type text into the currently focused Windows desktop window.", "parameters": {"type": "object", "properties": {"text": {"type": "string"}, "interval_ms": {"type": ["integer", "null"]}, "press_enter": {"type": "boolean"}}, "required": ["text"]}}},
    {"type": "function", "function": {"name": "desktop_keyboard_hotkey", "description": "Send a desktop hotkey combination such as Ctrl+S or Alt+Tab on Windows.", "parameters": {"type": "object", "properties": {"keys": {"type": "array", "items": {"type": "string"}}}, "required": ["keys"]}}},
    {"type": "function", "function": {"name": "desktop_find_image", "description": "Find a template image on the Windows desktop, within a region, or inside a window screenshot.", "parameters": {"type": "object", "properties": {"image_path": {"type": "string"}, "confidence": {"type": ["number", "null"]}, "search_region": {"type": ["object", "null"], "properties": {"x": {"type": "integer"}, "y": {"type": "integer"}, "width": {"type": "integer"}, "height": {"type": "integer"}}}, "window_title": {"type": ["string", "null"]}, "grayscale": {"type": ["boolean", "null"]}}, "required": ["image_path"]}}},
    {"type": "function", "function": {"name": "desktop_take_screenshot", "description": "Capture a screenshot of the Windows screen, a region, or a named window.", "parameters": {"type": "object", "properties": {"mode": {"type": "string", "enum": ["screen", "window", "region"]}, "window_title": {"type": ["string", "null"]}, "region": {"type": ["object", "null"] , "properties": {"x": {"type": "integer"}, "y": {"type": "integer"}, "width": {"type": "integer"}, "height": {"type": "integer"}}}, "save_name": {"type": ["string", "null"]}, "return_base64": {"type": "boolean"}}}}},
    {"type": "function", "function": {"name": "desktop_run_workflow", "description": "Run a multi-step Windows desktop workflow with logs, target-resolution steps, and optional failure screenshot capture.", "parameters": {"type": "object", "properties": {"name": {"type": ["string", "null"]}, "steps": {"type": "array", "items": {"type": "object"}}, "stop_on_error": {"type": "boolean"}, "rollback_on_failure": {"type": "boolean"}, "take_screenshot_on_error": {"type": "boolean"}}, "required": ["steps"]}}},
    {"type": "function", "function": {"name": "desktop_get_screen_size", "description": "Return the current primary Windows screen size.", "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {"name": "desktop_abort_workflow", "description": "Request workflow abortion before the next step executes.", "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {"name": "desktop_open_wechat", "description": "Preset action to open WeChat on Windows using common install paths or configured executable names.", "parameters": {"type": "object", "properties": {"wait_for_window": {"type": "boolean"}, "timeout_ms": {"type": ["integer", "null"]}}}}},
    {"type": "function", "function": {"name": "desktop_open_browser", "description": "Preset action to open a browser on Windows, optionally with a URL.", "parameters": {"type": "object", "properties": {"browser": {"type": ["string", "null"], "enum": ["chrome", "edge", "firefox", "iexplore", "browser"]}, "url": {"type": ["string", "null"]}, "wait_for_window": {"type": "boolean"}, "timeout_ms": {"type": ["integer", "null"]}}}}},
    {"type": "function", "function": {"name": "desktop_open_folder", "description": "Preset action to open a folder in Windows Explorer.", "parameters": {"type": "object", "properties": {"path": {"type": ["string", "null"]}, "wait_for_window": {"type": "boolean"}, "timeout_ms": {"type": ["integer", "null"]}}}}},
    {"type": "function", "function": {"name": "desktop_register_skill", "description": "Return registration metadata for the discoverable desktop_automation skill, including registered_skill_id.", "parameters": {"type": "object", "properties": {}}}},
]

FUNCTION_REGISTRY = {
    "desktop_launch_app": launch_app,
    "desktop_focus_window": focus_window,
    "desktop_list_windows": list_windows,
    "desktop_analyze_desktop_scene": analyze_desktop_scene,
    "desktop_resolve_target": resolve_target,
    "desktop_open_or_focus_target": open_or_focus_target,
    "desktop_verify_target": verify_window_target,
    "desktop_click_window_control": click_window_control,
    "desktop_minimize_current_window": minimize_current_window,
    "desktop_minimize_window": minimize_window,
    "desktop_show_desktop": show_desktop,
    "desktop_mouse_move": mouse_move,
    "desktop_mouse_click": mouse_click,
    "desktop_mouse_drag": mouse_drag,
    "desktop_keyboard_type": keyboard_type,
    "desktop_keyboard_hotkey": keyboard_hotkey,
    "desktop_find_image": find_image,
    "desktop_take_screenshot": take_screenshot,
    "desktop_run_workflow": run_workflow,
    "desktop_get_screen_size": get_screen_size,
    "desktop_abort_workflow": abort_workflow,
    "desktop_open_wechat": open_wechat,
    "desktop_open_browser": open_browser,
    "desktop_open_folder": open_folder,
    "desktop_register_skill": register_skill,
}
