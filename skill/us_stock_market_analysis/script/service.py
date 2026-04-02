from __future__ import annotations

from typing import Any, Dict, List, Optional

from .analysis_builder import build_analysis_result
from .data_provider import DataProviderError, fetch_history, fetch_market_snapshot
from .market_context import build_market_context
from .market_metrics import compute_market_metrics
from .symbol_resolver import resolve_symbol


DEFAULT_BENCHMARK_INDICES = ["^GSPC", "^IXIC", "^DJI"]


def resolve_us_stock_symbol(query: str, max_candidates: int = 5) -> Dict[str, Any]:
    return resolve_symbol(query=query, max_candidates=max_candidates)


def get_us_market_snapshot(
    indices: Optional[List[str]] = None,
    sector: Optional[str] = None,
    market_focus: Optional[str] = None,
) -> Dict[str, Any]:
    snapshot = fetch_market_snapshot(indices=indices or DEFAULT_BENCHMARK_INDICES)
    context = build_market_context(sector=sector, market_focus=market_focus, market_snapshot=snapshot)
    return {
        "status": "success" if snapshot.get("indices") else "partial_success",
        "indices": snapshot.get("indices", []),
        "errors": snapshot.get("errors", []),
        "market_context": context,
        "data_timestamp": snapshot.get("data_timestamp"),
        "data_source": snapshot.get("data_source"),
    }


def analyze_us_stock_market(
    symbol: Optional[str] = None,
    company_name: Optional[str] = None,
    sector: Optional[str] = None,
    market_focus: Optional[str] = None,
    benchmark_indices: Optional[List[str]] = None,
    period: Optional[str] = None,
    include_market_context: bool = True,
    include_technical_indicators: bool = True,
    include_news_or_earnings_hint: bool = False,
) -> Dict[str, Any]:
    query = {
        "symbol": symbol,
        "company_name": company_name,
        "sector": sector,
        "market_focus": market_focus,
        "benchmark_indices": benchmark_indices or DEFAULT_BENCHMARK_INDICES,
        "period": period or "3mo",
        "include_market_context": include_market_context,
        "include_technical_indicators": include_technical_indicators,
        "include_news_or_earnings_hint": include_news_or_earnings_hint,
    }

    resolved_symbol = symbol.upper() if symbol else None
    resolved_company_name = company_name
    resolver_result = None

    if not resolved_symbol and company_name:
        resolver_result = resolve_symbol(company_name)
        if resolver_result["status"] == "success" and resolver_result.get("exact_match"):
            resolved_symbol = resolver_result["exact_match"]["symbol"]
            resolved_company_name = resolver_result["exact_match"].get("company_name")
        elif resolver_result["status"] == "ambiguous":
            return {
                "status": "ambiguous",
                "query": query,
                "resolved_symbol": None,
                "company_name": None,
                "candidates": resolver_result.get("candidates", []),
                "analysis_summary_cn": "公司名称存在歧义，请优先提供股票代码，或从候选列表中指定目标标的。",
                "risk_warnings_cn": ["名称匹配存在歧义，错误映射可能导致分析失真。"],
                "data_timestamp": None,
                "data_source": "Yahoo Finance via yfinance",
                "notes": [resolver_result.get("message")],
            }
        else:
            return {
                "status": "not_found",
                "query": query,
                "resolved_symbol": None,
                "company_name": company_name,
                "analysis_summary_cn": "未能识别公司名称对应的美股标的，请尝试提供更准确的英文名称或股票代码。",
                "risk_warnings_cn": [resolver_result.get("message", "无法解析公司名称。")],
                "data_timestamp": None,
                "data_source": "Yahoo Finance via yfinance",
                "notes": [resolver_result.get("message")],
            }

    if not resolved_symbol and not company_name:
        snapshot = fetch_market_snapshot(indices=benchmark_indices or DEFAULT_BENCHMARK_INDICES)
        context = build_market_context(sector=sector, market_focus=market_focus, market_snapshot=snapshot)
        return {
            "status": "success",
            "query": query,
            "resolved_symbol": None,
            "company_name": None,
            "market_data": {},
            "key_metrics": {},
            "market_context": context,
            "analysis_summary_cn": "未指定个股，已返回美股主要指数与市场背景概览，可进一步补充股票代码获取个股分析。",
            "risk_warnings_cn": ["市场概览无法替代具体个股研究。", "以上内容仅供参考，不构成投资建议。"],
            "data_timestamp": snapshot.get("data_timestamp"),
            "data_source": snapshot.get("data_source"),
            "notes": ["当前请求走市场概览模式。"],
        }

    try:
        market_data = fetch_history(symbol=resolved_symbol, period=query["period"])
    except DataProviderError as exc:
        return {
            "status": "error",
            "query": query,
            "resolved_symbol": resolved_symbol,
            "company_name": resolved_company_name,
            "analysis_summary_cn": f"行情数据获取失败：{exc}",
            "risk_warnings_cn": ["请确认股票代码是否正确，或稍后重试。"],
            "data_timestamp": None,
            "data_source": "Yahoo Finance via yfinance",
            "notes": [str(exc)],
        }

    key_metrics = compute_market_metrics(market_data)
    if not include_technical_indicators:
        key_metrics.pop("moving_averages", None)
        key_metrics["technical_note"] = "已按参数关闭技术指标展示。"

    market_context = {}
    if include_market_context:
        snapshot = fetch_market_snapshot(indices=benchmark_indices or DEFAULT_BENCHMARK_INDICES)
        market_context = build_market_context(sector=sector, market_focus=market_focus, market_snapshot=snapshot)

    notes = []
    if include_news_or_earnings_hint:
        notes.append("新闻/财报影响分析当前为扩展位，首版仅保留接口提示，建议结合最新公告与主流财经媒体交叉验证。")
    if resolver_result:
        notes.append(resolver_result.get("message"))

    payload = {
        "status": "success",
        "query": query,
        "resolved_symbol": resolved_symbol,
        "company_name": resolved_company_name,
        "market_data": market_data,
        "key_metrics": key_metrics,
        "market_context": market_context,
        "data_timestamp": market_data.get("data_timestamp"),
        "data_source": market_data.get("data_source"),
        "notes": notes,
    }
    return build_analysis_result(payload)
