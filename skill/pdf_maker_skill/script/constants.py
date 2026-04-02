from __future__ import annotations

from reportlab.lib.pagesizes import A4, LETTER, landscape, portrait

PAGE_SIZES = {
    "A4": A4,
    "Letter": LETTER,
}

ORIENTATIONS = {
    "portrait": portrait,
    "landscape": landscape,
}

DEFAULT_MARGIN = 20.0
DEFAULT_OUTPUT_SUBDIR = "outputs"
SUPPORTED_INPUT_TYPES = {"text", "markdown", "html", "images"}


def get_page_size(page_size: str, orientation: str):
    if page_size not in PAGE_SIZES:
        raise ValueError("Unsupported page_size. Supported values: A4, Letter.")
    if orientation not in ORIENTATIONS:
        raise ValueError("Unsupported orientation. Supported values: portrait, landscape.")
    return ORIENTATIONS[orientation](PAGE_SIZES[page_size])
