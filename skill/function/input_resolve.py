# =============================================================================
# 将需求输入归一化为一段 Markdown 文本
# =============================================================================

from __future__ import annotations

from pathlib import Path
from typing import List, Union

from General_functions.utils import get_project_root

PROJECT_ROOT = Path(get_project_root()).resolve()

_MAX_BYTES = 512_000

_TEXT_SUFFIXES = {".md", ".txt", ".py", ".json", ".jsonl", ".yaml", ".yml"}

_SKIP_DIR_NAMES = {"__pycache__", ".git", "node_modules", "runs", "pending"}


def _read_file_safe(p: Path) -> str:
    try:
        data = p.read_bytes()
        if len(data) > _MAX_BYTES:
            data = data[:_MAX_BYTES]
        return data.decode("utf-8", errors="replace")
    except OSError:
        return ""


def _collect_dir(folder: Path, parts: List[str], prefix: str = "") -> None:
    for entry in sorted(folder.iterdir(), key=lambda x: x.name.lower()):
        rel = f"{prefix}{entry.name}" if prefix else entry.name
        if entry.is_dir():
            if entry.name in _SKIP_DIR_NAMES:
                continue
            _collect_dir(entry, parts, rel + "/")
            continue
        suf = entry.suffix.lower()
        if suf in _TEXT_SUFFIXES or entry.suffix == "":
            content = _read_file_safe(entry)
            parts.append(f"### 文件 `{rel}`\n\n```\n{content}\n```\n")


def resolve_requirement_input(
    requirement: Union[str, Path, List[Path], None],
) -> str:
    """
    支持：纯字符串、单个 Path、Path 列表（文件或目录）。
    相对路径相对于项目根。
    """
    if requirement is None:
        return ""
    if isinstance(requirement, str):
        return requirement.strip()

    paths: List[Path] = []
    if isinstance(requirement, Path):
        paths = [requirement]
    else:
        paths = list(requirement)

    parts: List[str] = []
    for raw in paths:
        p = Path(raw)
        if not p.is_absolute():
            p = PROJECT_ROOT / p
        p = p.resolve()
        if not p.exists():
            parts.append(f"（路径不存在，已跳过：{p}）\n")
            continue
        if p.is_file():
            parts.append(f"### 文件 `{p.relative_to(PROJECT_ROOT)}`\n\n")
            parts.append(_read_file_safe(p))
            parts.append("\n")
        elif p.is_dir():
            parts.append(f"### 目录 `{p.relative_to(PROJECT_ROOT)}`\n\n")
            _collect_dir(p, parts)

    return "\n".join(parts).strip()
