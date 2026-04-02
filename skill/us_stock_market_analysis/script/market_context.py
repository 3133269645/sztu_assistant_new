from __future__ import annotations

from typing import Any, Dict, List, Optional


SECTOR_REPRESENTATIVES: Dict[str, List[str]] = {
    "technology": ["AAPL", "MSFT", "NVDA", "AMD"],
    "communication services": ["META", "GOOGL"],
    "consumer cyclical": ["AMZN", "TSLA"],
    "ai": ["NVDA", "MSFT", "AMD", "META"],
    "semiconductor": ["NVDA", "AMD"],
}

FOCUS_HINTS: Dict[str, Dict[str, Any]] = {
    "ai": {
        "summary": "AI 主线通常更受纳指成长股、半导体链条和云计算资本开支预期影响。",
        "related_indices": ["^IXIC", "^GSPC"],
        "representative_symbols": ["NVDA", "MSFT", "AMD", "META"],
    },
    "nasdaq": {
        "summary": "纳指对大型科技股权重较高，常用于观察成长风格与风险偏好。",
        "related_indices": ["^IXIC"],
        "representative_symbols": ["AAPL", "MSFT", "NVDA", "META", "GOOGL"],
    },
    "rate cut": {
        "summary": "降息预期常影响成长股估值扩张，也会改变市场风险偏好。",
        "related_indices": ["^GSPC", "^IXIC", "^DJI"],
        "representative_symbols": ["AAPL", "MSFT", "AMZN", "TSLA"],
    },
}


def build_market_context(
    sector: Optional[str] = None,
    market_focus: Optional[str] = None,
    market_snapshot: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    normalized_sector = (sector or "").strip().lower()
    normalized_focus = (market_focus or "").strip().lower()

    representative_symbols: List[str] = []
    notes: List[str] = []
    related_indices: List[str] = []

    if normalized_sector:
        representative_symbols.extend(SECTOR_REPRESENTATIVES.get(normalized_sector, []))
        if representative_symbols:
            notes.append(f"行业维度参考了 {sector} 的代表性美股。")
        else:
            notes.append(f"暂未内置 {sector} 的专属代表股映射，将主要依据市场指数作背景说明。")

    if normalized_focus:
        focus_info = FOCUS_HINTS.get(normalized_focus)
        if focus_info:
            notes.append(focus_info["summary"])
            representative_symbols.extend(focus_info.get("representative_symbols", []))
            related_indices.extend(focus_info.get("related_indices", []))
        else:
            notes.append(f"市场关注点“{market_focus}”暂无专用知识模板，已返回基础市场快照供参考。")

    snapshot_brief = []
    if market_snapshot:
        for item in market_snapshot.get("indices", []):
            history = item.get("history", [])
            if len(history) >= 2:
                latest = history[-1].get("Close")
                previous = history[-2].get("Close")
                pct = None
                try:
                    if latest is not None and previous not in (None, 0):
                        pct = (float(latest) - float(previous)) / float(previous) * 100
                except Exception:
                    pct = None
                snapshot_brief.append({
                    "symbol": item.get("symbol"),
                    "name": item.get("display_name") or item.get("long_name"),
                    "latest_close": latest,
                    "daily_change_pct": round(pct, 2) if pct is not None else None,
                })

    return {
        "sector": sector,
        "market_focus": market_focus,
        "representative_symbols": list(dict.fromkeys(representative_symbols)),
        "related_indices": list(dict.fromkeys(related_indices)),
        "market_snapshot_brief": snapshot_brief,
        "notes_cn": notes,
    }
