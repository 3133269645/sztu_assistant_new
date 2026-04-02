from __future__ import annotations

from typing import Any, Dict, List, Optional

from script.service import analyze_us_stock_market, get_us_market_snapshot, resolve_us_stock_symbol

SKILL_ID = "us_stock_market_analysis"

TOOLS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "analyze_us_stock_market",
            "description": "Analyze U.S. stock quotes and return structured Chinese market analysis.",
            "parameters": {
                "type": "object",
                "properties": {
                    "symbol": {"type": ["string", "null"], "description": "U.S. stock ticker, such as AAPL."},
                    "company_name": {"type": ["string", "null"], "description": "Company name to resolve into a U.S. stock ticker."},
                    "sector": {"type": ["string", "null"], "description": "Sector name for market context, such as Technology."},
                    "market_focus": {"type": ["string", "null"], "description": "Market theme or focus, such as AI or Nasdaq."},
                    "benchmark_indices": {"type": ["array", "null"], "items": {"type": "string"}, "description": "Benchmark index symbols, such as ^GSPC or ^IXIC."},
                    "period": {"type": ["string", "null"], "description": "History window, such as 1d, 5d, 1mo, 3mo, 6mo, or 1y."},
                    "include_market_context": {"type": "boolean", "description": "Whether to include major index background and sector/theme context."},
                    "include_technical_indicators": {"type": "boolean", "description": "Whether to include lightweight technical indicators."},
                    "include_news_or_earnings_hint": {"type": "boolean", "description": "Whether to include extension note for news or earnings impact."}
                },
                "required": [],
                "additionalProperties": False
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "resolve_us_stock_symbol",
            "description": "Resolve a U.S. stock ticker from a company name or fuzzy query.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Ticker, company name, or fuzzy query."},
                    "max_candidates": {"type": ["integer", "null"], "description": "Maximum number of candidates to return."}
                },
                "required": ["query"],
                "additionalProperties": False
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_us_market_snapshot",
            "description": "Get major U.S. market index snapshot and light sector/theme context.",
            "parameters": {
                "type": "object",
                "properties": {
                    "indices": {"type": ["array", "null"], "items": {"type": "string"}, "description": "Index symbols to fetch."},
                    "sector": {"type": ["string", "null"], "description": "Sector for context enrichment."},
                    "market_focus": {"type": ["string", "null"], "description": "Market theme or focus for context enrichment."}
                },
                "required": [],
                "additionalProperties": False
            }
        }
    }
]


def analyze_us_stock_market_entry(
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
    return analyze_us_stock_market(
        symbol=symbol,
        company_name=company_name,
        sector=sector,
        market_focus=market_focus,
        benchmark_indices=benchmark_indices,
        period=period,
        include_market_context=include_market_context,
        include_technical_indicators=include_technical_indicators,
        include_news_or_earnings_hint=include_news_or_earnings_hint,
    )


def resolve_us_stock_symbol_entry(query: str, max_candidates: Optional[int] = 5) -> Dict[str, Any]:
    return resolve_us_stock_symbol(query=query, max_candidates=max_candidates or 5)


def get_us_market_snapshot_entry(
    indices: Optional[List[str]] = None,
    sector: Optional[str] = None,
    market_focus: Optional[str] = None,
) -> Dict[str, Any]:
    return get_us_market_snapshot(indices=indices, sector=sector, market_focus=market_focus)


FUNCTION_REGISTRY = {
    "analyze_us_stock_market": analyze_us_stock_market_entry,
    "resolve_us_stock_symbol": resolve_us_stock_symbol_entry,
    "get_us_market_snapshot": get_us_market_snapshot_entry,
}
