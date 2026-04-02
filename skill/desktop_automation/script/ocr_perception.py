# -*- coding: utf-8 -*-
"""Best-effort OCR helpers for desktop automation with optional dependency support."""

from __future__ import annotations

from typing import Any

from PIL import Image

from .logging_utils import exception_summary

try:
    import pytesseract
except Exception:  # pragma: no cover
    pytesseract = None



def ocr_available() -> bool:
    return pytesseract is not None



def extract_text_candidates(image_path: str, region: dict[str, int] | None = None) -> dict[str, Any]:
    if pytesseract is None:
        return {
            "ok": True,
            "engine": None,
            "available": False,
            "candidates": [],
            "message": "OCR dependency is not installed; OCR candidates are unavailable.",
        }
    try:
        image = Image.open(image_path)
        if region:
            left = int(region.get("x", 0))
            top = int(region.get("y", 0))
            width = int(region.get("width", 0))
            height = int(region.get("height", 0))
            image = image.crop((left, top, left + width, top + height))
        data = pytesseract.image_to_data(image, output_type=pytesseract.Output.DICT)
        candidates: list[dict[str, Any]] = []
        total = len(data.get("text", []))
        for index in range(total):
            text = str(data["text"][index] or "").strip()
            if not text:
                continue
            conf_raw = data.get("conf", ["-1"])[index]
            try:
                confidence = max(float(conf_raw), 0.0) / 100.0
            except Exception:
                confidence = 0.0
            candidates.append(
                {
                    "text": text,
                    "confidence": round(confidence, 4),
                    "bbox": {
                        "left": int(data["left"][index]),
                        "top": int(data["top"][index]),
                        "width": int(data["width"][index]),
                        "height": int(data["height"][index]),
                    },
                    "candidate_type": "ocr_text",
                }
            )
        return {"ok": True, "engine": "pytesseract", "available": True, "candidates": candidates}
    except Exception as exc:
        return {"ok": False, "available": True, "engine": "pytesseract", "candidates": [], **exception_summary(exc)}
