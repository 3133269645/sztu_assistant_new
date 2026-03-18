# =============================================================================
# 知识库结构化存储：JSONL 写入与读取，解析 Question/Answer/Keywords
# =============================================================================

import json
import os
import re
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from Logs.logs import setup_logging

logger = setup_logging()

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
KNOWLEDGE_JSONL_PATH = os.path.join(DATA_DIR, "knowledge.jsonl")


def _ensure_data_dir() -> None:
    os.makedirs(DATA_DIR, exist_ok=True)


def parse_summary_to_qa(summary: str) -> Tuple[str, str, str]:
    """
    从摘要文本中解析 Question、Answer、Keywords。
    摘要格式约定：Question: ... Answer: ... Keywords: ...
    若解析失败则返回 (整段 content, "", "") 作为 fallback。
    """
    if not summary or not summary.strip():
        return "", "", ""

    summary = summary.strip()
    question = ""
    answer = ""
    keywords = ""

    # 按常见标记切分（兼容多种写法）
    q_match = re.search(r"Question:\s*(.*?)(?=\n\s*Answer:|\n\s*Keywords:|\Z)", summary, re.DOTALL | re.IGNORECASE)
    if q_match:
        question = q_match.group(1).strip()

    a_match = re.search(r"Answer:\s*(.*?)(?=\n\s*Keywords:|\Z)", summary, re.DOTALL | re.IGNORECASE)
    if a_match:
        answer = a_match.group(1).strip()

    k_match = re.search(r"Keywords:\s*(.+?)(?=\n\n|\Z)", summary, re.DOTALL | re.IGNORECASE)
    if k_match:
        keywords = k_match.group(1).strip()

    if not question and not answer:
        return summary, "", ""
    return question, answer, keywords


def add_item(category: str, question: str, answer: str, keywords: str) -> str:
    """
    追加一条知识到 JSONL，返回新条目的 id。
    category: School | Personal | Other
    """
    _ensure_data_dir()
    item_id = str(uuid.uuid4())
    created_at = datetime.utcnow().isoformat() + "Z"
    record = {
        "id": item_id,
        "category": category,
        "question": question,
        "answer": answer,
        "keywords": keywords,
        "created_at": created_at,
    }
    with open(KNOWLEDGE_JSONL_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    logger.info("知识库写入 JSONL: category=%s id=%s", category, item_id)
    return item_id


def get_all_items() -> List[Dict[str, Any]]:
    """读取 JSONL 中全部条目，按写入顺序。"""
    if not os.path.isfile(KNOWLEDGE_JSONL_PATH):
        return []
    items = []
    with open(KNOWLEDGE_JSONL_PATH, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                items.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return items


def get_items_by_category(category: str) -> List[Dict[str, Any]]:
    """按类别返回知识条。"""
    return [x for x in get_all_items() if x.get("category") == category]


def get_jsonl_path() -> str:
    return KNOWLEDGE_JSONL_PATH
