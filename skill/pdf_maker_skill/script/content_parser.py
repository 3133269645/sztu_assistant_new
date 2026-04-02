from __future__ import annotations

import html as html_lib
import re
from typing import Iterable

from bs4 import BeautifulSoup, NavigableString, Tag
import markdown as markdown_lib


def markdown_to_html(markdown_text: str) -> str:
    return markdown_lib.markdown(markdown_text, extensions=["extra", "sane_lists"])


def html_to_plain_lines(html_text: str) -> list[str]:
    soup = BeautifulSoup(html_text, "html.parser")
    body = soup.body or soup
    lines: list[str] = []
    _append_from_node(body, lines, indent=0)
    cleaned = [line.rstrip() for line in lines]
    compact: list[str] = []
    previous_blank = False
    for line in cleaned:
        blank = not line.strip()
        if blank and previous_blank:
            continue
        compact.append(line)
        previous_blank = blank
    return compact or [html_lib.unescape(soup.get_text(" ", strip=True))]


BLOCK_TAGS = {"p", "div", "section", "article", "header", "footer", "blockquote"}
HEADING_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
LIST_TAGS = {"ul", "ol"}
BREAK_TAGS = {"br", "hr"}


def _append_from_node(node: Tag | NavigableString, lines: list[str], indent: int) -> None:
    if isinstance(node, NavigableString):
        text = _normalize_inline_text(str(node))
        if text:
            _append_text(lines, text, indent)
        return

    if not isinstance(node, Tag):
        return

    name = node.name.lower()

    if name in HEADING_TAGS:
        text = _normalize_inline_text(node.get_text(" ", strip=True))
        if text:
            lines.append("")
            lines.append(text)
            lines.append("")
        return

    if name in BREAK_TAGS:
        lines.append("")
        return

    if name == "li":
        text = _normalize_inline_text(node.get_text(" ", strip=True))
        if text:
            prefix = "  " * indent + "- "
            lines.append(prefix + text)
        for child in node.children:
            if isinstance(child, Tag) and child.name and child.name.lower() in LIST_TAGS:
                _append_from_node(child, lines, indent + 1)
        return

    if name in LIST_TAGS:
        lines.append("")
        for child in node.children:
            _append_from_node(child, lines, indent)
        lines.append("")
        return

    if name == "table":
        lines.append("")
        for row in node.find_all("tr"):
            cells = [ _normalize_inline_text(cell.get_text(" ", strip=True)) for cell in row.find_all(["th", "td"]) ]
            cells = [cell for cell in cells if cell]
            if cells:
                lines.append(" | ".join(cells))
        lines.append("")
        return

    if name in BLOCK_TAGS:
        lines.append("")
        for child in node.children:
            _append_from_node(child, lines, indent)
        lines.append("")
        return

    for child in node.children:
        _append_from_node(child, lines, indent)


def _append_text(lines: list[str], text: str, indent: int) -> None:
    if not lines:
        lines.append("")
    if lines[-1] == "":
        lines[-1] = ("  " * indent) + text
    else:
        lines[-1] += " " + text


def _normalize_inline_text(text: str) -> str:
    text = html_lib.unescape(text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()
