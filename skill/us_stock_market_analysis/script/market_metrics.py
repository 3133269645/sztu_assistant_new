from __future__ import annotations

import math
from typing import Any, Dict, List, Optional


PERFORMANCE_WINDOWS = {
    "1d": 1,
    "5d": 5,
    "1mo": 21,
    "3mo": 63,
    "6mo": 126,
    "1y": 252,
}


def _to_float(value: Any) -> Optional[float]:
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _extract_closes(history: List[Dict[str, Any]]) -> List[float]:
    closes: List[float] = []
    for row in history:
        close = _to_float(row.get("Close") or row.get("close"))
        if close is not None:
            closes.append(close)
    return closes


def _extract_volumes(history: List[Dict[str, Any]]) -> List[float]:
    volumes: List[float] = []
    for row in history:
        volume = _to_float(row.get("Volume") or row.get("volume"))
        if volume is not None:
            volumes.append(volume)
    return volumes


def _pct_change(current: Optional[float], base: Optional[float]) -> Optional[float]:
    if current is None or base in (None, 0):
        return None
    return (current - base) / base * 100


def compute_market_metrics(market_data: Dict[str, Any]) -> Dict[str, Any]:
    history = market_data.get("history", [])
    closes = _extract_closes(history)
    volumes = _extract_volumes(history)
    if len(closes) < 2:
        return {
            "latest_price": market_data.get("current_price"),
            "price_change": None,
            "price_change_pct": None,
            "period_high": None,
            "period_low": None,
            "average_volume": None,
            "latest_volume": None,
            "volume_ratio_vs_average": None,
            "annualized_volatility_pct": None,
            "period_performance": {},
            "moving_averages": {},
            "technical_note": "历史数据不足，无法计算完整指标。",
        }

    latest_price = closes[-1]
    previous_price = closes[-2]
    latest_volume = volumes[-1] if volumes else None
    average_volume = sum(volumes) / len(volumes) if volumes else None
    volume_ratio = (latest_volume / average_volume) if latest_volume is not None and average_volume not in (None, 0) else None

    daily_returns = []
    for index in range(1, len(closes)):
        prev = closes[index - 1]
        curr = closes[index]
        if prev:
            daily_returns.append((curr - prev) / prev)
    volatility_pct = None
    if len(daily_returns) >= 2:
        avg_return = sum(daily_returns) / len(daily_returns)
        variance = sum((item - avg_return) ** 2 for item in daily_returns) / (len(daily_returns) - 1)
        volatility_pct = math.sqrt(variance) * math.sqrt(252) * 100

    period_performance = {}
    for label, window in PERFORMANCE_WINDOWS.items():
        if len(closes) > window:
            base = closes[-window - 1]
            period_performance[label] = round(_pct_change(latest_price, base), 2)

    moving_averages = {}
    for window in (5, 20, 60):
        if len(closes) >= window:
            moving_averages[f"ma_{window}"] = round(sum(closes[-window:]) / window, 4)

    return {
        "latest_price": round(latest_price, 4),
        "price_change": round(latest_price - previous_price, 4),
        "price_change_pct": round(_pct_change(latest_price, previous_price) or 0, 2),
        "period_high": round(max(closes), 4),
        "period_low": round(min(closes), 4),
        "average_volume": round(average_volume, 2) if average_volume is not None else None,
        "latest_volume": latest_volume,
        "volume_ratio_vs_average": round(volume_ratio, 2) if volume_ratio is not None else None,
        "annualized_volatility_pct": round(volatility_pct, 2) if volatility_pct is not None else None,
        "period_performance": period_performance,
        "moving_averages": moving_averages,
        "technical_note": "技术指标为轻量版，当前提供均线与历史波动率参考。",
    }
