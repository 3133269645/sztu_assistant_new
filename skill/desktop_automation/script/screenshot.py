# -*- coding: utf-8 -*-
"""Screenshot helpers for desktop automation."""

from __future__ import annotations

import base64
import io
import os
from pathlib import Path
from typing import Any

from PIL import ImageGrab

from .app_control import _match_window
from .logging_utils import ensure_run_dir
from .models import Bounds, now_timestamp
from .safety import fail, ok, validate_region



def get_screen_size() -> dict[str, Any]:
    image = ImageGrab.grab()
    width, height = image.size
    return ok("Screen size collected.", width=width, height=height)



def _save_image(image, save_name: str | None = None) -> str:
    run_dir = ensure_run_dir("screenshots")
    filename = save_name or f"screenshot_{now_timestamp()}.png"
    path = run_dir / filename
    image.save(path)
    return str(path)



def take_screenshot(mode: str = "screen", window_title: str | None = None, region: dict[str, Any] | None = None, save_name: str | None = None, return_base64: bool = False) -> dict[str, Any]:
    try:
        mode = str(mode or "screen").lower()
        if mode == "screen":
            image = ImageGrab.grab()
        elif mode == "region":
            screen = ImageGrab.grab()
            parsed = validate_region(region, screen.size)
            bbox = (parsed["x"], parsed["y"], parsed["x"] + parsed["width"], parsed["y"] + parsed["height"])
            image = screen.crop(bbox)
        elif mode == "window":
            window = _match_window(title=window_title, title_contains=window_title)
            if window is None:
                return fail("No matching window was found for window screenshot.", window_title=window_title)
            bounds = Bounds(int(window.left), int(window.top), int(window.width), int(window.height))
            image = ImageGrab.grab(bbox=(bounds.left, bounds.top, bounds.right, bounds.bottom))
        else:
            return fail("Unsupported screenshot mode.", mode=mode)
        path = _save_image(image, save_name=save_name)
        payload = {
            "path": path,
            "size": {"width": image.size[0], "height": image.size[1]},
            "window_title": window_title,
            "mode": mode,
        }
        if return_base64:
            buf = io.BytesIO()
            image.save(buf, format="PNG")
            payload["base64"] = base64.b64encode(buf.getvalue()).decode("ascii")
        return ok("Screenshot captured.", **payload)
    except Exception as exc:
        return fail("Failed to take screenshot.", error=str(exc), mode=mode)
