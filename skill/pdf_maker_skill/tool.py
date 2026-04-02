from __future__ import annotations

import json
from typing import Any, Dict

from script.pdf_service import generate_pdf_result

SKILL_ID = "pdf_maker_skill"


def generate_pdf(
    input_type: str,
    content: str | None = None,
    image_paths: list[str] | None = None,
    output_filename: str | None = None,
    output_subdir: str | None = None,
    page_size: str = "A4",
    orientation: str = "portrait",
    margin: float | int | None = 20,
    margins: Dict[str, float | int] | None = None,
    title: str | None = None,
    encoding: str = "utf-8",
) -> Dict[str, Any]:
    return generate_pdf_result(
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


TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "generate_pdf",
            "description": "Generate a PDF from text, markdown, html, or images with basic page layout options.",
            "parameters": {
                "type": "object",
                "properties": {
                    "input_type": {
                        "type": "string",
                        "enum": ["text", "markdown", "html", "images"],
                        "description": "Source input type.",
                    },
                    "content": {
                        "type": "string",
                        "description": "Required for text, markdown, and html input types.",
                    },
                    "image_paths": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Required for images input type. Each path must exist.",
                    },
                    "output_filename": {
                        "type": "string",
                        "description": "Optional target PDF filename, with or without .pdf suffix.",
                    },
                    "output_subdir": {
                        "type": "string",
                        "description": "Optional output subdirectory under the skill folder.",
                    },
                    "page_size": {
                        "type": "string",
                        "enum": ["A4", "Letter"],
                        "description": "Page size.",
                    },
                    "orientation": {
                        "type": "string",
                        "enum": ["portrait", "landscape"],
                        "description": "Page orientation.",
                    },
                    "margin": {
                        "type": "number",
                        "description": "Uniform page margin in points. Ignored when margins is provided.",
                    },
                    "margins": {
                        "type": "object",
                        "description": "Per-side margins in points. Takes precedence over margin.",
                        "properties": {
                            "top": {"type": "number"},
                            "right": {"type": "number"},
                            "bottom": {"type": "number"},
                            "left": {"type": "number"},
                        },
                    },
                    "title": {
                        "type": "string",
                        "description": "Optional PDF title metadata.",
                    },
                    "encoding": {
                        "type": "string",
                        "description": "Text decoding hint for inputs. Default is utf-8.",
                    },
                },
                "required": ["input_type"],
            },
        },
    }
]

FUNCTION_REGISTRY = {"generate_pdf": generate_pdf}
