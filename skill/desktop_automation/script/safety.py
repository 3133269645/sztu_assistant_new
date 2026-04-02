# -*- coding: utf-8 -*-
"""Safety and validation helpers for desktop automation."""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

from .models import ActionResult
from .runtime_state import get_config

_LAST_ACTION_TS = 0.0


class SafetyError(Exception):
    """Raised when a request violates configured safety constraints."""



def _normalize_hotkey(keys: list[str]) -> str:
    return "+".join(str(k).strip().lower() for k in keys if str(k).strip())



def _extract_executable_token(command: str) -> str:
    value = str(command or "").strip().strip('"').strip("'")
    if not value:
        raise SafetyError("command is required")
    expanded = os.path.expandvars(os.path.expanduser(value))
    candidate_path = Path(expanded)
    if candidate_path.suffix:
        return candidate_path.name.lower()
    normalized = expanded.replace("/", "\\")
    return os.path.basename(normalized).lower() or normalized.lower()



def enforce_action_interval() -> None:
    global _LAST_ACTION_TS
    min_interval_ms = int(get_config().get("min_action_interval_ms") or 0)
    if min_interval_ms <= 0:
        _LAST_ACTION_TS = time.time()
        return
    delta = time.time() - _LAST_ACTION_TS
    need_sleep = (min_interval_ms / 1000.0) - delta
    if need_sleep > 0:
        time.sleep(need_sleep)
    _LAST_ACTION_TS = time.time()



def ensure_allowed_command(command: str) -> None:
    value = str(command or "").strip()
    if not value:
        raise SafetyError("command is required")
    allowed = [str(item).lower() for item in get_config().get("allowed_commands", [])]
    executable = _extract_executable_token(value)
    if executable not in allowed:
        raise SafetyError(f"Command '{executable}' is not allowed by the desktop automation policy.")



def ensure_button_allowed(button: str) -> None:
    normalized = str(button or "left").lower()
    if normalized == "right" and not bool(get_config().get("allow_right_click", False)):
        raise SafetyError("Right click is disabled by configuration.")



def ensure_hotkeys_allowed(keys: list[str]) -> None:
    config = get_config()
    if not bool(config.get("allow_hotkeys", True)):
        raise SafetyError("Hotkeys are disabled by configuration.")
    normalized = _normalize_hotkey(keys)
    blocked = {str(item).lower() for item in config.get("blocked_hotkeys", [])}
    if normalized in blocked:
        raise SafetyError(f"Hotkey '{normalized}' is blocked by policy.")



def validate_coordinates(x: int | None, y: int | None, screen_size: tuple[int, int]) -> None:
    if x is None or y is None:
        raise SafetyError("Both x and y are required for coordinate-based action.")
    width, height = screen_size
    if not (0 <= int(x) < width and 0 <= int(y) < height):
        raise SafetyError(f"Coordinates ({x}, {y}) are outside the screen bounds {screen_size}.")



def validate_region(region: dict[str, Any] | None, screen_size: tuple[int, int] | None = None) -> dict[str, int] | None:
    if region is None:
        return None
    required = ["x", "y", "width", "height"]
    missing = [key for key in required if key not in region]
    if missing:
        raise SafetyError(f"Region is missing required keys: {', '.join(missing)}")
    parsed = {key: int(region[key]) for key in required}
    if parsed["width"] <= 0 or parsed["height"] <= 0:
        raise SafetyError("Region width and height must be positive.")
    if screen_size:
        width, height = screen_size
        if parsed["x"] < 0 or parsed["y"] < 0 or parsed["x"] + parsed["width"] > width or parsed["y"] + parsed["height"] > height:
            raise SafetyError(f"Region {parsed} is outside the screen bounds {screen_size}.")
    return parsed



def validate_workflow_steps(steps: list[dict[str, Any]]) -> None:
    max_steps = int(get_config().get("max_workflow_steps") or 50)
    if not isinstance(steps, list) or not steps:
        raise SafetyError("steps must be a non-empty array")
    if len(steps) > max_steps:
        raise SafetyError(f"Workflow step count exceeds configured maximum of {max_steps}.")
    for index, step in enumerate(steps):
        if not isinstance(step, dict) or not step.get("action"):
            raise SafetyError(f"Workflow step at index {index} must be an object with an action field.")



def ok(message: str, **data: Any) -> dict[str, Any]:
    return ActionResult(ok=True, message=message, data=data or None).to_dict()



def fail(message: str, **data: Any) -> dict[str, Any]:
    return ActionResult(ok=False, message=message, data=data or None).to_dict()
