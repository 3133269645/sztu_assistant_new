from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

import pandas as pd
import yfinance as yf


DEFAULT_INDEX_MAP: Dict[str, Dict[str, str]] = {
    "^GSPC": {"symbol": "^GSPC", "name": "标普500指数"},
    "^IXIC": {"symbol": "^IXIC", "name": "纳斯达克综合指数"},
    "^DJI": {"symbol": "^DJI", "name": "道琼斯工业平均指数"},
    "^RUT": {"symbol": "^RUT", "name": "罗素2000指数"},
}


class DataProviderError(Exception):
    pass


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_float(value: Any) -> Optional[float]:
    if value is None or pd.isna(value):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def fetch_history(symbol: str, period: str = "3mo", interval: str = "1d") -> Dict[str, Any]:
    if not symbol:
        raise DataProviderError("symbol is required")

    ticker = yf.Ticker(symbol)
    history = ticker.history(period=period, interval=interval, auto_adjust=False)
    if history is None or history.empty:
        raise DataProviderError(f"No market data returned for symbol: {symbol}")

    history = history.reset_index()
    if "Date" in history.columns:
        history["Date"] = history["Date"].astype(str)
    elif "Datetime" in history.columns:
        history["Datetime"] = history["Datetime"].astype(str)

    info = {}
    fast_info = {}
    try:
        info = ticker.info or {}
    except Exception:
        info = {}
    try:
        fi = ticker.fast_info
        fast_info = dict(fi) if fi is not None else {}
    except Exception:
        fast_info = {}

    return {
        "symbol": symbol.upper(),
        "history": history.to_dict(orient="records"),
        "currency": info.get("currency") or fast_info.get("currency"),
        "exchange": info.get("exchange") or fast_info.get("exchange"),
        "short_name": info.get("shortName") or info.get("longName") or symbol.upper(),
        "long_name": info.get("longName") or info.get("shortName") or symbol.upper(),
        "sector": info.get("sector"),
        "industry": info.get("industry"),
        "market_cap": _safe_float(info.get("marketCap") or fast_info.get("market_cap")),
        "fifty_two_week_high": _safe_float(info.get("fiftyTwoWeekHigh") or fast_info.get("year_high")),
        "fifty_two_week_low": _safe_float(info.get("fiftyTwoWeekLow") or fast_info.get("year_low")),
        "previous_close": _safe_float(info.get("previousClose") or fast_info.get("previous_close")),
        "current_price": _safe_float(info.get("currentPrice") or fast_info.get("lastPrice") or fast_info.get("last_price")),
        "data_timestamp": _utc_now(),
        "data_source": "Yahoo Finance via yfinance",
    }


def fetch_market_snapshot(indices: Optional[Iterable[str]] = None, period: str = "1mo", interval: str = "1d") -> Dict[str, Any]:
    target_indices = list(indices or DEFAULT_INDEX_MAP.keys())
    results: List[Dict[str, Any]] = []
    errors: List[Dict[str, str]] = []
    for symbol in target_indices:
        try:
            item = fetch_history(symbol, period=period, interval=interval)
            item["display_name"] = DEFAULT_INDEX_MAP.get(symbol, {}).get("name", symbol)
            results.append(item)
        except Exception as exc:
            errors.append({"symbol": symbol, "message": str(exc)})
    return {
        "indices": results,
        "errors": errors,
        "data_timestamp": _utc_now(),
        "data_source": "Yahoo Finance via yfinance",
    }
