# -*- coding: utf-8 -*-
"""Image matching for desktop automation."""

from __future__ import annotations

from typing import Any

import cv2
import numpy as np
from PIL import ImageGrab

from .app_control import _match_window
from .models import MatchResult
from .safety import fail, ok, validate_region



def _capture_array(search_region: dict[str, Any] | None = None, window_title: str | None = None):
    if window_title:
        window = _match_window(title=window_title, title_contains=window_title)
        if window is None:
            raise RuntimeError(f"No matching window was found: {window_title}")
        bbox = (int(window.left), int(window.top), int(window.left + window.width), int(window.top + window.height))
        image = ImageGrab.grab(bbox=bbox)
        offset = {"x": bbox[0], "y": bbox[1]}
    else:
        image = ImageGrab.grab()
        offset = {"x": 0, "y": 0}
        if search_region:
            parsed = validate_region(search_region, image.size)
            bbox = (parsed["x"], parsed["y"], parsed["x"] + parsed["width"], parsed["y"] + parsed["height"])
            image = image.crop(bbox)
            offset = {"x": parsed["x"], "y": parsed["y"]}
    arr = cv2.cvtColor(np.array(image), cv2.COLOR_RGB2BGR)
    return arr, offset



def find_image(image_path: str, confidence: float | None = None, search_region: dict[str, Any] | None = None, window_title: str | None = None, grayscale: bool | None = None) -> dict[str, Any]:
    try:
        template = cv2.imread(image_path, cv2.IMREAD_GRAYSCALE if grayscale else cv2.IMREAD_COLOR)
        if template is None:
            return fail("Template image could not be loaded.", image_path=image_path)
        haystack, offset = _capture_array(search_region=search_region, window_title=window_title)
        if grayscale:
            haystack = cv2.cvtColor(haystack, cv2.COLOR_BGR2GRAY)
        result = cv2.matchTemplate(haystack, template, cv2.TM_CCOEFF_NORMED)
        _, max_val, _, max_loc = cv2.minMaxLoc(result)
        threshold = float(confidence if confidence is not None else 0.9)
        matched = max_val >= threshold
        bbox = {
            "x": int(max_loc[0] + offset["x"]),
            "y": int(max_loc[1] + offset["y"]),
            "width": int(template.shape[1]),
            "height": int(template.shape[0]),
        }
        center = {"x": int(bbox["x"] + bbox["width"] / 2), "y": int(bbox["y"] + bbox["height"] / 2)}
        data = MatchResult(matched=matched, center=center if matched else None, bbox=bbox if matched else None, score=float(max_val)).to_dict()
        return ok("Image search finished.", image_path=image_path, **data)
    except Exception as exc:
        return fail("Failed to find image.", error=str(exc), image_path=image_path)
