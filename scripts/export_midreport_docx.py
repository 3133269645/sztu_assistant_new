# -*- coding: utf-8 -*-
"""将 毕业论文中期报告.md 转为标准中文论文格式的 .docx（本科常用：宋体小四、黑体标题、1.5 倍行距）。"""
from __future__ import annotations

import re
import sys
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

# 字号（pt）：二号 22，三号 16，四号 14，小四 12，五号 10.5
PT_TITLE_DOC = 22  # 文档大标题
PT_H1 = 16  # 章级（对应 ##）
PT_H2 = 14  # 节级（对应 ###）
PT_BODY = 12  # 小四 正文
PT_CODE = 10.5  # 五号 代码块
PT_NOTE = 12  # 说明块

FIRST_LINE_INDENT = Pt(24)  # 2 个汉字约 2×12pt


def _set_run_eastasia(run, east_asia: str, western: str = "Times New Roman") -> None:
    run.font.name = western
    run._element.rPr.rFonts.set(qn("w:eastAsia"), east_asia)


def _style_body_paragraph(p) -> None:
    pf = p.paragraph_format
    pf.line_spacing_rule = WD_LINE_SPACING.MULTIPLE
    pf.line_spacing = 1.5
    pf.first_line_indent = FIRST_LINE_INDENT
    pf.space_after = Pt(6)


def _style_heading_paragraph(p, *, space_before: float = 12, space_after: float = 6) -> None:
    pf = p.paragraph_format
    pf.line_spacing_rule = WD_LINE_SPACING.MULTIPLE
    pf.line_spacing = 1.5
    pf.first_line_indent = Pt(0)
    pf.space_before = Pt(space_before)
    pf.space_after = Pt(space_after)


def _style_code_paragraph(p) -> None:
    pf = p.paragraph_format
    pf.line_spacing_rule = WD_LINE_SPACING.SINGLE
    pf.first_line_indent = Pt(0)
    pf.left_indent = Cm(0.74)
    pf.space_after = Pt(3)


def export_md_to_docx(md_path: Path, out_path: Path) -> None:
    text = md_path.read_text(encoding="utf-8")
    lines = text.splitlines()

    doc = Document()
    sec = doc.sections[0]
    sec.top_margin = Cm(2.54)
    sec.bottom_margin = Cm(2.54)
    sec.left_margin = Cm(3.17)
    sec.right_margin = Cm(3.17)

    normal = doc.styles["Normal"]
    normal.font.size = Pt(PT_BODY)
    normal.font.name = "Times New Roman"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")

    i = 0
    in_code = False
    code_buf: list[str] = []

    def flush_code() -> None:
        nonlocal code_buf
        if not code_buf:
            return
        p = doc.add_paragraph()
        _style_code_paragraph(p)
        run = p.add_run("\n".join(code_buf))
        _set_run_eastasia(run, "宋体", "Consolas")
        run.font.size = Pt(PT_CODE)
        code_buf = []

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        if stripped.startswith("```"):
            if in_code:
                flush_code()
                in_code = False
            else:
                in_code = True
            i += 1
            continue

        if in_code:
            code_buf.append(line)
            i += 1
            continue

        if stripped == "---":
            doc.add_paragraph()
            i += 1
            continue

        if not stripped:
            i += 1
            continue

        if stripped.startswith("# ") and not stripped.startswith("## "):
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            _style_heading_paragraph(p, space_before=0, space_after=12)
            run = p.add_run(stripped[2:].strip())
            _set_run_eastasia(run, "黑体")
            run.font.size = Pt(PT_TITLE_DOC)
            run.bold = True
            i += 1
            continue

        if stripped.startswith("## ") and not stripped.startswith("### "):
            p = doc.add_paragraph()
            _style_heading_paragraph(p)
            run = p.add_run(stripped[3:].strip())
            _set_run_eastasia(run, "黑体")
            run.font.size = Pt(PT_H1)
            run.bold = True
            i += 1
            continue

        if stripped.startswith("### "):
            p = doc.add_paragraph()
            _style_heading_paragraph(p, space_before=8, space_after=4)
            run = p.add_run(stripped[4:].strip())
            _set_run_eastasia(run, "黑体")
            run.font.size = Pt(PT_H2)
            run.bold = True
            i += 1
            continue

        if stripped.startswith("> "):
            note = stripped[2:].lstrip()
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Cm(0.74)
            p.paragraph_format.space_after = Pt(6)
            p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.MULTIPLE
            p.paragraph_format.line_spacing = 1.5
            p.paragraph_format.first_line_indent = Pt(0)
            # 说明文字：楷体小四（无楷体则 Word 会回退）
            parts = re.split(r"(\*\*.+?\*\*)", note)
            for part in parts:
                if not part:
                    continue
                if part.startswith("**") and part.endswith("**"):
                    inner = part[2:-2]
                    r = p.add_run(inner)
                    _set_run_eastasia(r, "楷体")
                    r.font.size = Pt(PT_NOTE)
                    r.bold = True
                else:
                    inner = re.sub(r"`([^`]+)`", r"\1", part)
                    r = p.add_run(inner)
                    _set_run_eastasia(r, "楷体")
                    r.font.size = Pt(PT_NOTE)
            i += 1
            continue

        if stripped.startswith("- "):
            body = stripped[2:]
            p = doc.add_paragraph(style="List Bullet")
            p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.MULTIPLE
            p.paragraph_format.line_spacing = 1.5
            p.paragraph_format.first_line_indent = Pt(0)
            p.paragraph_format.left_indent = Cm(0.74)
            p.paragraph_format.space_after = Pt(3)
            parts = re.split(r"(\*\*.+?\*\*)", body)
            for part in parts:
                if not part:
                    continue
                if part.startswith("**") and part.endswith("**"):
                    inner = part[2:-2]
                    r = p.add_run(inner)
                    _set_run_eastasia(r, "宋体")
                    r.font.size = Pt(PT_BODY)
                    r.bold = True
                else:
                    inner = re.sub(r"`([^`]+)`", r"\1", part)
                    r = p.add_run(inner)
                    _set_run_eastasia(r, "宋体")
                    r.font.size = Pt(PT_BODY)
            i += 1
            continue

        # 普通段落（含加粗、行内代码）
        p = doc.add_paragraph()
        _style_body_paragraph(p)
        parts = re.split(r"(\*\*.+?\*\*)", stripped)
        for part in parts:
            if not part:
                continue
            if part.startswith("**") and part.endswith("**"):
                inner = part[2:-2]
                r = p.add_run(inner)
                _set_run_eastasia(r, "宋体")
                r.font.size = Pt(PT_BODY)
                r.bold = True
            else:
                inner = re.sub(r"`([^`]+)`", r"\1", part)
                r = p.add_run(inner)
                _set_run_eastasia(r, "宋体")
                r.font.size = Pt(PT_BODY)
        i += 1

    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_path))


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    md = root / "毕业论文中期报告.md"
    out = root / "毕业论文中期报告.docx"
    if not md.is_file():
        print(f"未找到: {md}", file=sys.stderr)
        sys.exit(1)
    export_md_to_docx(md, out)
    print(f"已生成: {out}")


if __name__ == "__main__":
    main()
