from __future__ import annotations

from pathlib import Path
from typing import Iterable

from PIL import Image
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image as RLImage, PageBreak, Paragraph, SimpleDocTemplate, Spacer

REGISTERED_FONT_NAME = "Helvetica"


def register_best_effort_font() -> str:
    global REGISTERED_FONT_NAME
    if REGISTERED_FONT_NAME != "Helvetica":
        return REGISTERED_FONT_NAME

    candidates = [
        ("MicrosoftYaHei", r"C:\\Windows\\Fonts\\msyh.ttc"),
        ("SimHei", r"C:\\Windows\\Fonts\\simhei.ttf"),
        ("SimSun", r"C:\\Windows\\Fonts\\simsun.ttc"),
    ]
    for name, path in candidates:
        try:
            pdfmetrics.registerFont(TTFont(name, path))
            REGISTERED_FONT_NAME = name
            return REGISTERED_FONT_NAME
        except Exception:
            continue

    for cid_name in ("STSong-Light",):
        try:
            pdfmetrics.registerFont(UnicodeCIDFont(cid_name))
            REGISTERED_FONT_NAME = cid_name
            return REGISTERED_FONT_NAME
        except Exception:
            continue

    return REGISTERED_FONT_NAME


def build_styles(base_font_name: str):
    styles = getSampleStyleSheet()
    body = ParagraphStyle(
        "PdfMakerBody",
        parent=styles["BodyText"],
        fontName=base_font_name,
        fontSize=11,
        leading=16,
        textColor=colors.black,
        spaceAfter=6,
    )
    title = ParagraphStyle(
        "PdfMakerTitle",
        parent=styles["Title"],
        fontName=base_font_name,
        fontSize=16,
        leading=20,
        spaceAfter=12,
    )
    return title, body


def make_document(output_path: Path, page_size, margins: dict[str, float]):
    return SimpleDocTemplate(
        str(output_path),
        pagesize=page_size,
        leftMargin=margins["left"],
        rightMargin=margins["right"],
        topMargin=margins["top"],
        bottomMargin=margins["bottom"],
        title=output_path.stem,
    )


def lines_to_story(lines: list[str], title: str | None, base_font_name: str):
    title_style, body_style = build_styles(base_font_name)
    story = []
    if title:
        story.append(Paragraph(_escape_text(title), title_style))
        story.append(Spacer(1, 8))
    for line in lines:
        if line.strip():
            story.append(Paragraph(_escape_text(line), body_style))
        else:
            story.append(Spacer(1, 8))
    return story


def image_paths_to_story(image_paths: list[Path], doc, title: str | None, base_font_name: str):
    title_style, _ = build_styles(base_font_name)
    story = []
    max_width = doc.width
    title_block_height = 28 if title else 0
    max_height_first_page = max(doc.height - title_block_height, doc.height * 0.75)
    max_height_other_pages = doc.height

    for index, image_path in enumerate(image_paths, start=1):
        if index > 1:
            story.append(PageBreak())
        if index == 1 and title:
            story.append(Paragraph(_escape_text(title), title_style))
            story.append(Spacer(1, 8))

        max_height = max_height_first_page if index == 1 else max_height_other_pages
        image = RLImage(str(image_path))
        width, height = _fit_image(image_path, max_width=max_width, max_height=max_height)
        image.drawWidth = width
        image.drawHeight = height
        story.append(image)
    return story


def _fit_image(image_path: Path, max_width: float, max_height: float) -> tuple[float, float]:
    with Image.open(image_path) as img:
        width, height = img.size
    width = float(width)
    height = float(height)
    ratio = min(max_width / width, max_height / height, 1.0)
    return width * ratio, height * ratio


def _escape_text(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("\n", "<br/>")
    )
