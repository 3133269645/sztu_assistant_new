from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .constants import (
    DEFAULT_MARGIN,
    DEFAULT_OUTPUT_SUBDIR,
    SUPPORTED_INPUT_TYPES,
    get_page_size,
)
from .content_parser import html_to_plain_lines, markdown_to_html
from .file_utils import (
    SKILL_DIR,
    ensure_dir,
    is_within,
    make_run_id,
    normalize_existing_image_path,
    safe_filename,
    safe_subdir,
)
from .pdf_builder import (
    image_paths_to_story,
    lines_to_story,
    make_document,
    register_best_effort_font,
)


def generate_pdf_result(
    input_type: str,
    content: str | None = None,
    image_paths: list[str] | None = None,
    output_filename: str | None = None,
    output_subdir: str | None = None,
    page_size: str = "A4",
    orientation: str = "portrait",
    margin: float | int | None = DEFAULT_MARGIN,
    margins: dict[str, float | int] | None = None,
    title: str | None = None,
    encoding: str = "utf-8",
) -> dict[str, Any]:
    try:
        normalized = _validate_and_normalize(
            input_type=input_type,
            content=content,
            image_paths=image_paths,
            output_filename=output_filename,
            output_subdir=output_subdir,
            page_size=page_size,
            orientation=orientation,
            margin=margin,
            margins=margins,
            title=title,
            encoding=encoding,
        )
        return _generate(normalized)
    except Exception as exc:
        return {
            "status": "error",
            "message": str(exc),
            "run_id": None,
            "run_dir": None,
            "relative_path": None,
            "file_path": None,
            "accessible_path": None,
            "input_type": input_type,
            "output_filename": output_filename,
            "final_report_path": None,
        }


def _validate_and_normalize(**kwargs) -> dict[str, Any]:
    input_type = (kwargs.get("input_type") or "").strip().lower()
    if input_type not in SUPPORTED_INPUT_TYPES:
        raise ValueError("Unsupported input_type. Supported values: text, markdown, html, images.")

    content = kwargs.get("content")
    image_paths = kwargs.get("image_paths") or []
    if input_type in {"text", "markdown", "html"}:
        if content is None or not str(content).strip():
            raise ValueError("Content must not be empty for text, markdown, or html input.")
        content = str(content)
    if input_type == "images":
        if not image_paths:
            raise ValueError("image_paths must contain at least one existing image file for images input.")
        image_paths = [normalize_existing_image_path(path) for path in image_paths]

    page_size = (kwargs.get("page_size") or "A4").strip()
    orientation = (kwargs.get("orientation") or "portrait").strip().lower()
    resolved_page_size = get_page_size(page_size, orientation)
    resolved_margins = _normalize_margins(kwargs.get("margin"), kwargs.get("margins"))

    output_subdir = safe_subdir(kwargs.get("output_subdir"), DEFAULT_OUTPUT_SUBDIR)
    output_dir = ensure_dir(SKILL_DIR / output_subdir)
    if not is_within(SKILL_DIR, output_dir):
        raise ValueError("output_subdir must stay within the skill directory.")

    run_id = make_run_id()
    run_dir = ensure_dir(output_dir / run_id)
    output_filename = safe_filename(kwargs.get("output_filename"), default_stem=f"pdf_{input_type}_{run_id}")
    output_path = run_dir / output_filename
    final_report_path = run_dir / "final_report.json"

    return {
        "input_type": input_type,
        "content": content,
        "image_paths": image_paths,
        "page_size": page_size,
        "orientation": orientation,
        "resolved_page_size": resolved_page_size,
        "margins": resolved_margins,
        "title": kwargs.get("title") or output_path.stem,
        "encoding": kwargs.get("encoding") or "utf-8",
        "output_filename": output_filename,
        "output_path": output_path,
        "run_id": run_id,
        "run_dir": run_dir,
        "final_report_path": final_report_path,
    }


def _normalize_margins(margin: float | int | None, margins: dict[str, float | int] | None) -> dict[str, float]:
    if margins:
        base = {}
        for side in ("top", "right", "bottom", "left"):
            value = margins.get(side, DEFAULT_MARGIN)
            base[side] = _validate_margin_value(value, side)
        return base
    value = _validate_margin_value(DEFAULT_MARGIN if margin is None else margin, "margin")
    return {"top": value, "right": value, "bottom": value, "left": value}


def _validate_margin_value(value: float | int, field_name: str) -> float:
    try:
        numeric = float(value)
    except Exception as exc:
        raise ValueError(f"{field_name} must be a number.") from exc
    if numeric < 0:
        raise ValueError(f"{field_name} must not be negative.")
    return numeric


def _generate(payload: dict[str, Any]) -> dict[str, Any]:
    font_name = register_best_effort_font()
    doc = make_document(payload["output_path"], payload["resolved_page_size"], payload["margins"])

    if payload["input_type"] == "images":
        story = image_paths_to_story(payload["image_paths"], doc, payload["title"], font_name)
    else:
        if payload["input_type"] == "markdown":
            html_text = markdown_to_html(payload["content"])
            lines = html_to_plain_lines(html_text)
        elif payload["input_type"] == "html":
            lines = html_to_plain_lines(payload["content"])
        else:
            lines = [line.rstrip() for line in payload["content"].splitlines()] or [payload["content"]]
        story = lines_to_story(lines, payload["title"], font_name)

    doc.build(story)
    report = _build_report(payload)
    payload["final_report_path"].write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def _build_report(payload: dict[str, Any]) -> dict[str, Any]:
    relative_pdf_path = payload["output_path"].relative_to(SKILL_DIR).as_posix()
    relative_run_dir = payload["run_dir"].relative_to(SKILL_DIR).as_posix()
    relative_report_path = payload["final_report_path"].relative_to(SKILL_DIR).as_posix()
    return {
        "status": "success",
        "message": "PDF generated successfully.",
        "run_id": payload["run_id"],
        "run_dir": relative_run_dir,
        "relative_path": relative_pdf_path,
        "file_path": str(payload["output_path"].resolve()),
        "accessible_path": relative_pdf_path,
        "input_type": payload["input_type"],
        "output_filename": payload["output_filename"],
        "final_report_path": relative_report_path,
        "page_size": payload["page_size"],
        "orientation": payload["orientation"],
        "margins": payload["margins"],
        "title": payload["title"],
    }
