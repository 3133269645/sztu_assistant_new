from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional


DEFAULT_SYMBOL_MAP: Dict[str, Dict[str, Any]] = {
    "AAPL": {"symbol": "AAPL", "company_name": "Apple Inc.", "aliases": ["apple", "apple inc", "苹果", "苹果公司"], "sector": "Technology"},
    "MSFT": {"symbol": "MSFT", "company_name": "Microsoft Corporation", "aliases": ["microsoft", "微软", "微软公司"], "sector": "Technology"},
    "NVDA": {"symbol": "NVDA", "company_name": "NVIDIA Corporation", "aliases": ["nvidia", "英伟达", "輝達"], "sector": "Technology"},
    "AMZN": {"symbol": "AMZN", "company_name": "Amazon.com, Inc.", "aliases": ["amazon", "亚马逊", "亚马逊公司"], "sector": "Consumer Cyclical"},
    "META": {"symbol": "META", "company_name": "Meta Platforms, Inc.", "aliases": ["meta", "facebook", "脸书"], "sector": "Communication Services"},
    "GOOGL": {"symbol": "GOOGL", "company_name": "Alphabet Inc.", "aliases": ["alphabet", "google", "谷歌"], "sector": "Communication Services"},
    "TSLA": {"symbol": "TSLA", "company_name": "Tesla, Inc.", "aliases": ["tesla", "特斯拉"], "sector": "Consumer Cyclical"},
    "AMD": {"symbol": "AMD", "company_name": "Advanced Micro Devices, Inc.", "aliases": ["amd", "超微"], "sector": "Technology"},
}


@dataclass
class ResolveResult:
    status: str
    query: str
    exact_match: Optional[Dict[str, Any]]
    candidates: List[Dict[str, Any]]
    message: str


def _normalize_query(query: str) -> str:
    return " ".join((query or "").strip().lower().split())


def resolve_symbol(query: str, max_candidates: int = 5) -> Dict[str, Any]:
    normalized = _normalize_query(query)
    if not normalized:
        return ResolveResult(
            status="error",
            query=query,
            exact_match=None,
            candidates=[],
            message="查询内容不能为空。",
        ).__dict__

    if normalized.upper() in DEFAULT_SYMBOL_MAP:
        exact = DEFAULT_SYMBOL_MAP[normalized.upper()].copy()
        return ResolveResult(
            status="success",
            query=query,
            exact_match=exact,
            candidates=[exact],
            message="已按股票代码精确匹配。",
        ).__dict__

    candidates: List[Dict[str, Any]] = []
    for item in DEFAULT_SYMBOL_MAP.values():
        aliases = [alias.lower() for alias in item.get("aliases", [])]
        company_name = item.get("company_name", "").lower()
        symbol = item.get("symbol", "").lower()
        if normalized == company_name or normalized in aliases:
            candidates.insert(0, item.copy())
            continue
        if normalized in company_name or normalized in symbol or any(normalized in alias for alias in aliases):
            candidates.append(item.copy())

    deduped: List[Dict[str, Any]] = []
    seen = set()
    for item in candidates:
        symbol = item["symbol"]
        if symbol not in seen:
            deduped.append(item)
            seen.add(symbol)

    if len(deduped) == 1:
        return ResolveResult(
            status="success",
            query=query,
            exact_match=deduped[0],
            candidates=deduped,
            message="已按公司名称或别名匹配到唯一标的。",
        ).__dict__

    if deduped:
        return ResolveResult(
            status="ambiguous",
            query=query,
            exact_match=None,
            candidates=deduped[: max(1, max_candidates)],
            message="存在多个可能标的，请结合股票代码进一步确认。",
        ).__dict__

    return ResolveResult(
        status="not_found",
        query=query,
        exact_match=None,
        candidates=[],
        message="未在内置映射中找到匹配标的，可尝试输入更准确的股票代码或英文公司名。",
    ).__dict__
