# =============================================================================
# 文档助手工具函数：读取、写入、列表三个核心操作
# =============================================================================

import os
import csv
import json
import io
import re
import datetime
import logging
from typing import Dict, List, Optional, Union

from General_functions.utils import resolve_and_validate_path, resolve_project_path
from Tool.run_cmd import path_is_under_allowed_cmd_dirs

logger = logging.getLogger(__name__)

SUPPORTED_EXTENSIONS = {".txt", ".csv", ".docx", ".md", ".json"}

_DOC_ALLOWED_ERR = "路径不在 Web「工具设置」允许的 CMD 工作目录内；请用 run_cmd 在允许路径下准备目录，或请用户调整允许目录。"


def _reject_if_not_allowed(abs_path: str) -> Optional[str]:
    """若不允许则返回错误文案，否则返回 None。"""
    if path_is_under_allowed_cmd_dirs(abs_path):
        return None
    return _DOC_ALLOWED_ERR


def read_document(file_path: str) -> Dict[str, Union[str, bool]]:
    """
    读取指定路径的文档文件，解析后以 Markdown 格式返回内容。
    支持格式：txt / csv / docx / md / json
    路径为相对路径时，基于项目根（sztu_new）解析，例如 web/static/temp_docs/xxx.docx。
    """
    resolved = resolve_and_validate_path(file_path, "file")
    if resolved is None:
        logger.warning("read_document 文件不存在或路径无效: %s", file_path)
        return {"success": False, "error": f"文件不存在: {file_path}"}
    file_path = resolved
    denied = _reject_if_not_allowed(file_path)
    if denied:
        return {"success": False, "error": denied}
    logger.info("read_document 请求路径: %s, 存在: %s", file_path, True)

    ext = os.path.splitext(file_path)[1].lower()
    if ext not in SUPPORTED_EXTENSIONS:
        return {"success": False, "error": f"不支持的文件格式: {ext}，支持: {', '.join(SUPPORTED_EXTENSIONS)}"}

    try:
        if ext in (".txt", ".md"):
            with open(file_path, "r", encoding="utf-8") as f:
                content = f.read()
            logger.info("read_document txt/md 成功, 内容长度: %s", len(content))
            return {"success": True, "file_path": file_path, "format": ext, "content": content}

        elif ext == ".json":
            with open(file_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            content = f"```json\n{json.dumps(data, ensure_ascii=False, indent=2)}\n```"
            return {"success": True, "file_path": file_path, "format": ext, "content": content}

        elif ext == ".csv":
            return _read_csv(file_path)

        elif ext == ".docx":
            out = _read_docx(file_path)
            if out.get("success") and out.get("content"):
                logger.info("read_document docx 成功, 内容长度: %s", len(out["content"]))
            elif not out.get("success"):
                logger.warning("read_document docx 失败: %s", out.get("error"))
            return out

    except Exception as e:
        logger.error("读取文件失败 [%s]: %s", file_path, e, exc_info=True)
        return {"success": False, "error": f"读取失败: {str(e)}"}


def write_document(file_path: str, content: str, file_type: str = "") -> Dict[str, Union[str, bool]]:
    """
    在指定路径创建或覆写文档文件。
    file_type 可选，不提供时从 file_path 后缀推断。
    支持格式：txt / csv / docx / md / json
    路径为相对路径时，基于项目根（sztu_new）解析。
    """
    resolved_write = resolve_project_path(file_path)
    if resolved_write is None:
        return {"success": False, "error": f"路径无效或超出项目根: {file_path}"}
    file_path = resolved_write
    denied = _reject_if_not_allowed(file_path)
    if denied:
        return {"success": False, "error": denied}
    ext = file_type.lower().strip() if file_type else os.path.splitext(file_path)[1].lower()
    if not ext.startswith("."):
        ext = "." + ext

    if ext not in SUPPORTED_EXTENSIONS:
        return {"success": False, "error": f"不支持的文件格式: {ext}，支持: {', '.join(SUPPORTED_EXTENSIONS)}"}

    try:
        os.makedirs(os.path.dirname(file_path) or ".", exist_ok=True)

        if ext in (".txt", ".md"):
            with open(file_path, "w", encoding="utf-8") as f:
                f.write(content)

        elif ext == ".json":
            try:
                data = json.loads(content)
            except json.JSONDecodeError:
                data = content
            with open(file_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)

        elif ext == ".csv":
            _write_csv(file_path, content)

        elif ext == ".docx":
            _write_docx(file_path, content)

        logger.info("文件写入成功: %s", file_path)
        return {"success": True, "file_path": file_path, "format": ext, "message": f"文件已成功写入: {file_path}"}

    except Exception as e:
        logger.error("写入文件失败 [%s]: %s", file_path, e)
        return {"success": False, "error": f"写入失败: {str(e)}"}


def list_documents(directory: str = ".") -> Dict[str, Union[str, bool, list]]:
    """
    列出指定目录下所有支持格式的文档文件，返回文件名、大小和修改时间。
    路径为相对路径时，基于项目根（sztu_new）解析。
    """
    resolved = resolve_and_validate_path(directory, "dir")
    if resolved is None:
        return {"success": False, "error": f"目录不存在: {directory}"}
    directory = resolved
    denied = _reject_if_not_allowed(directory)
    if denied:
        return {"success": False, "error": denied}

    try:
        files = []
        for name in sorted(os.listdir(directory)):
            full_path = os.path.join(directory, name)
            if not os.path.isfile(full_path):
                continue
            ext = os.path.splitext(name)[1].lower()
            if ext not in SUPPORTED_EXTENSIONS:
                continue
            stat = os.stat(full_path)
            size_kb = round(stat.st_size / 1024, 1)
            mtime = datetime.datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
            files.append({"name": name, "path": full_path, "size_kb": size_kb, "modified": mtime, "type": ext})

        return {"success": True, "directory": directory, "count": len(files), "files": files}

    except Exception as e:
        logger.error("列出文件失败 [%s]: %s", directory, e)
        return {"success": False, "error": f"列出文件失败: {str(e)}"}


# ---------------------------------------------------------------------------
# 内部辅助函数
# ---------------------------------------------------------------------------

def _read_csv(file_path: str) -> Dict[str, Union[str, bool]]:
    """读取 CSV 文件并转换为 Markdown 表格"""
    with open(file_path, "r", encoding="utf-8", newline="") as f:
        reader = csv.reader(f)
        rows = list(reader)

    if not rows:
        return {"success": True, "file_path": file_path, "format": ".csv", "content": "（空文件）"}

    header = rows[0]
    md_lines = ["| " + " | ".join(header) + " |"]
    md_lines.append("| " + " | ".join(["---"] * len(header)) + " |")
    for row in rows[1:]:
        # 补齐列数
        padded = row + [""] * (len(header) - len(row))
        md_lines.append("| " + " | ".join(padded[:len(header)]) + " |")

    content = "\n".join(md_lines)
    return {"success": True, "file_path": file_path, "format": ".csv", "content": content}


def _read_docx(file_path: str) -> Dict[str, Union[str, bool]]:
    """读取 docx 文件，提取段落与表格，转为 Markdown"""
    try:
        from docx import Document
    except ImportError:
        return {"success": False, "error": "缺少 python-docx 库，请先安装: pip install python-docx"}

    try:
        doc = Document(file_path)
    except Exception as e:
        logger.warning("_read_docx 打开文件失败: %s", e)
        return {"success": False, "error": f"无法打开 docx 文件: {str(e)}"}

    md_parts = []

    for element in doc.element.body:
        tag = element.tag.split("}")[-1]

        if tag == "p":
            para = None
            for p in doc.paragraphs:
                if p._element is element:
                    para = p
                    break
            if para is None:
                continue
            text = para.text.strip()
            if not text:
                continue
            style_name = (para.style.name or "").lower()
            if "heading 1" in style_name:
                md_parts.append(f"# {text}")
            elif "heading 2" in style_name:
                md_parts.append(f"## {text}")
            elif "heading 3" in style_name:
                md_parts.append(f"### {text}")
            elif "heading" in style_name:
                md_parts.append(f"#### {text}")
            else:
                md_parts.append(text)

        elif tag == "tbl":
            table = None
            for t in doc.tables:
                if t._element is element:
                    table = t
                    break
            if table is None:
                continue
            rows = []
            for row in table.rows:
                cells = [cell.text.strip() for cell in row.cells]
                rows.append(cells)
            if rows:
                col_count = max(len(r) for r in rows)
                header = rows[0] + [""] * (col_count - len(rows[0]))
                md_parts.append("| " + " | ".join(header) + " |")
                md_parts.append("| " + " | ".join(["---"] * col_count) + " |")
                for row in rows[1:]:
                    padded = row + [""] * (col_count - len(row))
                    md_parts.append("| " + " | ".join(padded) + " |")

    content = "\n\n".join(md_parts)
    if not content.strip():
        logger.warning("_read_docx 提取内容为空: %s", file_path)
    return {"success": True, "file_path": file_path, "format": ".docx", "content": content or "（文档无正文内容或格式暂不支持解析）"}


def _write_csv(file_path: str, content: str) -> None:
    """将文本内容写为 CSV 文件，优先尝试解析 Markdown 表格，否则按行写入"""
    rows = []
    lines = content.strip().split("\n")
    # 尝试解析 Markdown 表格（以 | 开头的行）
    md_table_lines = [l for l in lines if l.strip().startswith("|")]
    if md_table_lines:
        for line in md_table_lines:
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if all(c.replace("-", "") == "" for c in cells):
                continue
            rows.append(cells)
    else:
        for line in lines:
            if "," in line:
                rows.append(line.split(","))
            else:
                rows.append([line])

    with open(file_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerows(rows)


def _set_docx_cjk_font(doc, font_name="宋体"):
    """为 docx 的 Normal 与各级 Heading 设置中文字体，避免在 Word 中打开出现乱码。"""
    try:
        from docx.oxml.ns import qn
    except ImportError:
        return
    for style_name in ("Normal", "Heading 1", "Heading 2", "Heading 3", "Heading 4"):
        try:
            style = doc.styles[style_name]
            style.font.name = font_name
            rPr = style.element.get_or_add_rPr()
            rFonts = rPr.get_or_add_rFonts()
            rFonts.set(qn("w:eastAsia"), font_name)
        except (KeyError, AttributeError):
            pass


def _write_docx(file_path: str, content: str) -> None:
    """将 Markdown 风格的文本写为 docx 文件，自动识别标题层级；并设置中文字体避免乱码。"""
    try:
        from docx import Document
    except ImportError:
        raise ImportError("缺少 python-docx 库，请先安装: pip install python-docx")

    doc = Document()
    _set_docx_cjk_font(doc, font_name="宋体")
    for line in content.split("\n"):
        stripped = line.strip()
        if not stripped:
            continue
        heading_match = re.match(r"^(#{1,4})\s+(.+)$", stripped)
        if heading_match:
            level = len(heading_match.group(1))
            doc.add_heading(heading_match.group(2), level=level)
        elif stripped.startswith("|") and "|" in stripped[1:]:
            # 跳过 Markdown 表格分隔符行
            cells = [c.strip() for c in stripped.strip("|").split("|")]
            if all(c.replace("-", "") == "" for c in cells):
                continue
            doc.add_paragraph(stripped)
        else:
            doc.add_paragraph(stripped)
    doc.save(file_path)
