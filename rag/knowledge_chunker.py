# =============================================================================
# 知识库分块：语义分块、重叠、块元数据（item_id, category, keywords）
# =============================================================================

import re
from typing import Any, Dict, List

from Logs.logs import setup_logging

logger = setup_logging()

# 默认块长度（字符）、重叠长度
DEFAULT_CHUNK_SIZE = 512
DEFAULT_OVERLAP = 80


def _split_sentences(text: str) -> List[str]:
    """按句号、问号、感叹号、换行切分为句子。"""
    if not text or not text.strip():
        return []
    # 按常见句子边界分割，保留分隔符在上一句末尾
    parts = re.split(r"(?<=[。！？\n])\s*", text.strip())
    return [p.strip() for p in parts if p.strip()]


def chunk_item(
    item_id: str,
    category: str,
    question: str,
    answer: str,
    keywords: str,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    overlap: int = DEFAULT_OVERLAP,
) -> List[Dict[str, Any]]:
    """
    将一条知识（Question + Answer）切分为带元数据的块。
    若内容过短则返回单块；过长则按句边界与 chunk_size 切分，块间 overlap 字符。
    返回列表，每项: {"text": str, "metadata": {"item_id", "category", "keywords", "chunk_index"}}
    """
    content = f"Question: {question}\nAnswer: {answer}".strip()
    if not content:
        return []

    metadata_base = {
        "item_id": item_id,
        "category": category,
        "keywords": keywords,
    }

    if len(content) <= chunk_size:
        return [
            {
                "text": content,
                "metadata": {**metadata_base, "chunk_index": 0},
            }
        ]

    sentences = _split_sentences(content)
    if not sentences:
        return [{"text": content, "metadata": {**metadata_base, "chunk_index": 0}}]

    chunks: List[Dict[str, Any]] = []
    current: List[str] = []
    current_len = 0
    chunk_index = 0

    for sent in sentences:
        sent_len = len(sent) + 1
        if current_len + sent_len <= chunk_size:
            current.append(sent)
            current_len += sent_len
        else:
            if current:
                text = " ".join(current)
                chunks.append({
                    "text": text,
                    "metadata": {**metadata_base, "chunk_index": chunk_index},
                })
                chunk_index += 1
            # overlap: 从当前块末尾保留 overlap 字符作为下一块开头
            overlap_sents: List[str] = []
            overlap_len = 0
            for s in reversed(current):
                if overlap_len + len(s) + 1 <= overlap:
                    overlap_sents.insert(0, s)
                    overlap_len += len(s) + 1
                else:
                    break
            current = overlap_sents
            current_len = sum(len(s) + 1 for s in current)
            current.append(sent)
            current_len += sent_len

    if current:
        chunks.append({
            "text": " ".join(current),
            "metadata": {**metadata_base, "chunk_index": chunk_index},
        })

    return chunks
