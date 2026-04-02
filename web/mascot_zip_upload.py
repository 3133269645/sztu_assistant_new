# =============================================================================
# 看板娘 Live2D：上传 ZIP（内含模型文件夹），安全解压并定位 *.model3.json
# =============================================================================

from __future__ import annotations

import json
import os
import shutil
import zipfile
from typing import Iterable, List, Optional, Tuple, Union

# 压缩包与解压上限
MAX_ZIP_BYTES = 100 * 1024 * 1024  # 100 MiB
MAX_UNCOMPRESSED_TOTAL = 350 * 1024 * 1024
MAX_FILES = 10000

# 允许解压的扩展名（Live2D 常见资源）；.model3.json 等单独判断
# cmo3 / can3：Cubism 工程侧模型与基本动态数据（与运行时 moc3 不同，部分导出会带）
# psd：Photoshop 分层源文件，部分模型包会一并放入（非可执行）
_ALLOWED_EXT = {
    ".json",
    ".png",
    ".jpg",
    ".jpeg",
    ".moc3",
    ".cmo3",
    ".can3",
    ".wav",
    ".mp3",
    ".txt",
    ".frag",
    ".vert",
    ".bmp",
    ".gif",
    ".webp",
    ".psd",
}

_BLOCKED_EXT = {
    ".exe",
    ".bat",
    ".cmd",
    ".ps1",
    ".dll",
    ".scr",
    ".com",
    ".msi",
    ".vbs",
    ".js",
    ".jar",
    ".sh",
}

# Windows 文件名非法字符；ZIP 内名因编码错乱时可能含 | 等，open() 会 OSError 22
_WIN_BAD_FILENAME_CHARS = frozenset('<>:"/\\|?*')


def _sanitize_path_segment(seg: str) -> str:
    """将单段路径中的非法字符替换为下划线，避免 Windows 上 Errno 22。"""
    out: List[str] = []
    for c in seg:
        if ord(c) < 32 or c in _WIN_BAD_FILENAME_CHARS:
            out.append("_")
        else:
            out.append(c)
    s = "".join(out).strip(" .")
    if not s:
        s = "_"
    return s


def _sanitize_rel_path(name: str) -> str:
    """对相对路径的每一段做 sanitize，保持目录结构。"""
    name = name.replace("\\", "/").strip("/")
    parts = [p for p in name.split("/") if p and p != "."]
    if not parts:
        return ""
    return "/".join(_sanitize_path_segment(p) for p in parts)


def _is_safe_zip_path(name: str) -> bool:
    if not name or name.startswith("/") or ".." in name:
        return False
    # 禁止绝对路径片段
    parts = name.replace("\\", "/").split("/")
    for p in parts:
        if p == "..":
            return False
    return True


def _is_allowed_member(filename: str) -> bool:
    """是否允许写入该文件（防可执行文件）。"""
    lower = filename.lower()
    if lower.endswith(".model3.json"):
        return True
    if lower.endswith(".motion3.json"):
        return True
    if lower.endswith(".physics3.json"):
        return True
    if lower.endswith(".pose3.json"):
        return True
    if lower.endswith(".cdi3.json"):
        return True
    ext = os.path.splitext(lower)[1]
    if ext in _BLOCKED_EXT:
        return False
    return ext in _ALLOWED_EXT


def _is_under(parent: str, child: str) -> bool:
    parent = os.path.abspath(parent)
    child = os.path.abspath(child)
    try:
        return os.path.commonpath([parent, child]) == parent
    except ValueError:
        return False


def zip_precheck(zip_path: str) -> None:
    """解压前检查总大小与路径。"""
    total = 0
    n = 0
    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            name = info.filename.replace("\\", "/")
            if not _is_safe_zip_path(name):
                raise ValueError("压缩包内包含非法路径")
            if not _is_allowed_member(name):
                raise ValueError(f"不支持的文件类型: {name}")
            total += info.file_size
            n += 1
            if n > MAX_FILES:
                raise ValueError("压缩包内文件数量过多")
        if total > MAX_UNCOMPRESSED_TOTAL:
            raise ValueError("解压后体积过大")


def safe_extract_zip(zip_path: str, dest_dir: str) -> None:
    """将 zip 解压到 dest_dir（防路径穿越）。"""
    dest_dir = os.path.abspath(dest_dir)
    os.makedirs(dest_dir, exist_ok=True)
    zip_precheck(zip_path)
    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            name = info.filename.replace("\\", "/")
            if not _is_safe_zip_path(name):
                raise ValueError("压缩包内包含非法路径")
            if not _is_allowed_member(name):
                raise ValueError(f"不支持的文件类型: {name}")
            safe_rel = _sanitize_rel_path(name)
            if not safe_rel:
                raise ValueError("压缩包内路径无效")
            parts = [p for p in safe_rel.split("/") if p and p != "."]
            target = os.path.join(dest_dir, *parts)
            if not _is_under(dest_dir, target):
                raise ValueError("压缩包路径不安全")
            parent = os.path.dirname(target)
            if parent:
                os.makedirs(parent, exist_ok=True)
            with zf.open(info) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)


def _model3_sort_key(p: str) -> Tuple[int, int, str]:
    pl = p.lower()
    bias = 0
    if "runtime" in pl:
        bias -= 1000
    return (bias, len(p), p)


def find_all_model3_json(root: str) -> List[str]:
    """目录下全部 *.model3.json，排序规则与 find_model3_json 首选一致。"""
    root = os.path.abspath(root)
    found: list[str] = []
    for dirpath, _, files in os.walk(root):
        for f in files:
            if f.lower().endswith(".model3.json"):
                found.append(os.path.join(dirpath, f))
    found.sort(key=_model3_sort_key)
    return found


def find_model3_json(root: str) -> Optional[str]:
    """在目录下递归查找第一个 *.model3.json（优先含 runtime 的路径）。"""
    all_paths = find_all_model3_json(root)
    return all_paths[0] if all_paths else None


def safe_write_folder_files(dest_dir: str, items: Iterable[Tuple[str, Union[bytes, bytearray]]]) -> None:
    """
    将 (相对路径, 内容) 写入 dest_dir，规则与 zip 解压一致（防穿越、扩展名白名单）。
    先校验总体积与数量，再写入。
    """
    dest_dir = os.path.abspath(dest_dir)
    os.makedirs(dest_dir, exist_ok=True)
    batch: List[Tuple[str, bytes]] = []
    total = 0
    n = 0
    for rel, content in items:
        raw = bytes(content)
        name = rel.replace("\\", "/")
        if not _is_safe_zip_path(name):
            raise ValueError("文件夹内包含非法路径")
        if not _is_allowed_member(name):
            raise ValueError(f"不支持的文件类型: {name}")
        total += len(raw)
        n += 1
        if n > MAX_FILES:
            raise ValueError("文件数量过多")
        if total > MAX_UNCOMPRESSED_TOTAL:
            raise ValueError("总体积过大")
        batch.append((name, raw))
    for name, raw in batch:
        safe_rel = _sanitize_rel_path(name)
        if not safe_rel:
            raise ValueError("文件夹内路径无效")
        parts = [p for p in safe_rel.split("/") if p and p != "."]
        target = os.path.join(dest_dir, *parts)
        if not _is_under(dest_dir, target):
            raise ValueError("路径不安全")
        parent = os.path.dirname(target)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(target, "wb") as dst:
            dst.write(raw)


def static_file_to_url(mascot_static_dir: str, abs_file: str) -> str:
    """mascot_static_dir 为项目根 mascot/static 绝对路径，生成 /static/mascot/... URL。"""
    root = os.path.abspath(mascot_static_dir)
    abs_file = os.path.abspath(abs_file)
    rel = os.path.relpath(abs_file, root).replace("\\", "/")
    if rel.startswith(".."):
        raise ValueError("路径不在 mascot/static 目录下")
    return "/static/mascot/" + rel


def try_read_canvas_from_model3(model3_path: str) -> Tuple[Optional[int], Optional[int]]:
    """尝试从 model3.json 读取画布尺寸（不同版本字段可能不同，失败则返回 None）。"""
    try:
        with open(model3_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return None, None
        # Cubism 3/4 常见：CanvasInfo 在嵌套结构中，部分版本在顶层
        for key in ("CanvasInfo", "canvasInfo"):
            ci = data.get(key)
            if isinstance(ci, dict):
                cw = ci.get("CanvasWidth") or ci.get("canvasWidth")
                ch = ci.get("CanvasHeight") or ci.get("canvasHeight")
                if cw is not None and ch is not None:
                    try:
                        return int(float(cw)), int(float(ch))
                    except (TypeError, ValueError):
                        pass
        # 部分文件在 FileReferences 同目录的 moc 中引用
        fr = data.get("FileReferences")
        if isinstance(fr, dict):
            moc = fr.get("Moc")
            if isinstance(moc, str) and moc:
                pass

    except Exception:
        pass
    return None, None
