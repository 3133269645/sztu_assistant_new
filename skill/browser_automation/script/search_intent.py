# -*- coding: utf-8 -*-
"""Rule-based search intent parsing (supports Chinese instructions)."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from .config_loader import cfg_get

SITE_MAP: Dict[str, Dict[str, Any]] = {
    "baidu": {"home": "https://www.baidu.com/", "keywords": ["百度", "baidu"]},
    "bing": {"home": "https://www.bing.com/", "keywords": ["必应", "bing"]},
    "google": {"home": "https://www.google.com/", "keywords": ["谷歌", "google"]},
    "sogou": {"home": "https://www.sogou.com/", "keywords": ["搜狗", "sogou"]},
}

SEARCH_VERBS = [
    "搜索一下", "搜一下", "检索一下", "查询一下", "查一下", "搜索下", "搜下", "检索下", "查询下", "查下", "搜索", "搜", "检索", "查询", "查", "找",
]
PREFIX_FILLER_RE = re.compile(r"^(?:请|帮我|麻烦你|麻烦|想|我想|我要|我想要|去|先去|先|然后|再|给我|替我)+")
EMPTY_QUERY_RE = re.compile(r"^(?:一下|下|吧|哈|呀|啊|啦|呢|哦|嘛|呗|一下吧|一下哈)*$")


def site_home(site: str) -> str:
    normalized = (site or "").strip().lower()
    if normalized in SITE_MAP:
        return SITE_MAP[normalized]["home"]
    if re.match(r"^https?://", normalized):
        return normalized
    return "https://" + normalized


def strip_wrapping_quotes(text: str) -> str:
    text = (text or "").strip()
    if len(text) >= 2 and ((text[0] == text[-1] == '"') or (text[0] == text[-1] == "'") or (text[0] == text[-1] == "“") or (text[0] == text[-1] == "”")):
        return text[1:-1].strip()
    return text


def normalize_instruction_text(text: str) -> str:
    text = re.sub(r"[\t\r\n]+", " ", text or "")
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def normalize_query_candidate(candidate: str) -> Optional[str]:
    candidate = (candidate or "").strip()
    candidate = re.sub(r"^[：:，,、;；\s]+", "", candidate)
    candidate = re.sub(r"[。.!！?？]+$", "", candidate).strip()
    candidate = strip_wrapping_quotes(candidate)
    candidate = PREFIX_FILLER_RE.sub("", candidate).strip()
    candidate = re.sub(r"\s*(?:吧|哈|呀|啊|啦|呢|哦|嘛|呗)+$", "", candidate).strip()
    candidate = strip_wrapping_quotes(candidate)
    if not candidate or EMPTY_QUERY_RE.fullmatch(candidate):
        return None
    if candidate in SEARCH_VERBS:
        return None
    if len(candidate) <= 2 and any(verb.startswith(candidate) or candidate in verb for verb in SEARCH_VERBS):
        return None
    return candidate


def extract_query_from_text(text: str) -> Optional[str]:
    normalized = normalize_instruction_text(text)
    if not normalized:
        return None
    quoted = re.search(r"[“\"']([^“\"']+)[”\"']", normalized)
    if quoted:
        query = normalize_query_candidate(quoted.group(1))
        if query:
            return query
    patterns = [
        r"(?:打开|进入|去)\s*[^，,。；;]*?(?:搜索一下|搜一下|检索一下|查询一下|查一下|搜索下|搜下|检索下|查询下|查下|搜索|搜|检索|查询|查|找)(?P<query>.+)$",
        r"(?:搜索一下|搜一下|检索一下|查询一下|查一下|搜索下|搜下|检索下|查询下|查下|搜索|搜|检索|查询|查|找)(?P<query>.+)$",
    ]
    for pattern in patterns:
        match = re.search(pattern, normalized)
        if not match:
            continue
        query = normalize_query_candidate(match.group("query") or "")
        if query:
            return query
        return None
    return None


def parse_search_intent(instruction: str, default_site: Optional[str] = None) -> Dict[str, Any]:
    text = normalize_instruction_text(instruction or "")
    if not text:
        return {"ok": False, "warnings": ["empty_instruction"], "confidence": 0.0}
    fallback_site = (default_site or cfg_get("default_site", "baidu") or "baidu").lower()
    selected_site = None
    score = 0
    lowered = text.lower()
    for site, meta in SITE_MAP.items():
        if any(keyword.lower() in lowered for keyword in meta.get("keywords", [])):
            selected_site = site
            score += 2
            break
    if not selected_site:
        selected_site = fallback_site
        score += 1
    query = extract_query_from_text(text)
    if query:
        score += 3
    warnings: List[str] = []
    if not query:
        warnings.append("missing_search_query")
    return {
        "ok": bool(query),
        "site": selected_site,
        "search_query": query,
        "confidence": min(1.0, score / 6.0),
        "warnings": warnings,
    }
