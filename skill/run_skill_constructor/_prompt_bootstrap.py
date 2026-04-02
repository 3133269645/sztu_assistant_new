# =============================================================================
# Skill 构建流水线：系统提示词预载（skill_standard + 角色行为准则）
# =============================================================================

from __future__ import annotations

from pathlib import Path

from skill.function.standard_store import read_skill_standard

BEHAVIOR_FILENAME = "行为准则.md"
_MAX_CHARS_PER_BLOCK = 48_000


def _clip(text: str, limit: int) -> str:
    t = text or ""
    if len(t) <= limit:
        return t
    return t[:limit] + "\n\n…（已截断）"


def load_preamble(behavior_md: Path) -> str:
    """
    在角色专属 system prompt 之前拼接：全局 skill_standard + 本角色 行为准则.md。
    behavior_md：通常为 Path(__file__).resolve().parent / BEHAVIOR_FILENAME
    """
    chunks: list[str] = []
    std = _clip(read_skill_standard().strip(), _MAX_CHARS_PER_BLOCK)
    if std:
        chunks.append(
            "## Skill 编写规范（系统已预载 `skill/skill_standard.md` 全文）\n\n"
            "以下内容与仓库中该文件一致；若需核对是否被并发修改，仍可调用 **read_skill_standard**。\n\n"
            + std
        )
    try:
        raw = behavior_md.read_text(encoding="utf-8", errors="replace").strip() if behavior_md.is_file() else ""
    except OSError:
        raw = ""
    raw = _clip(raw, _MAX_CHARS_PER_BLOCK)
    if raw:
        chunks.append("## 本角色行为准则（系统已预载）\n\n" + raw)
    if not chunks:
        return ""
    return "\n\n---\n\n".join(chunks) + "\n\n---\n\n"
