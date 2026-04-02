from __future__ import annotations

from typing import Any, Dict, List


def _format_pct(value: Any) -> str:
    if value is None:
        return "暂无"
    return f"{float(value):.2f}%"


def _format_num(value: Any) -> str:
    if value is None:
        return "暂无"
    try:
        value = float(value)
        if abs(value) >= 1_000_000_000:
            return f"{value / 1_000_000_000:.2f}B"
        if abs(value) >= 1_000_000:
            return f"{value / 1_000_000:.2f}M"
        return f"{value:.2f}"
    except Exception:
        return str(value)


def build_analysis_result(payload: Dict[str, Any]) -> Dict[str, Any]:
    query = payload.get("query", {})
    market_data = payload.get("market_data", {})
    key_metrics = payload.get("key_metrics", {})
    market_context = payload.get("market_context", {})

    symbol = payload.get("resolved_symbol") or market_data.get("symbol")
    company_name = payload.get("company_name") or market_data.get("long_name") or symbol
    summary_parts: List[str] = []

    if symbol:
        summary_parts.append(f"标的 {company_name}（{symbol}）最新价约为 {_format_num(key_metrics.get('latest_price'))}。")
        summary_parts.append(
            f"最近一个交易日涨跌幅为 {_format_pct(key_metrics.get('price_change_pct'))}，"
            f"区间高低点分别为 {_format_num(key_metrics.get('period_high'))} / {_format_num(key_metrics.get('period_low'))}。"
        )
        summary_parts.append(
            f"成交量方面，最新成交量 {_format_num(key_metrics.get('latest_volume'))}，"
            f"相对区间平均量能倍数为 {_format_num(key_metrics.get('volume_ratio_vs_average'))}。"
        )
        if key_metrics.get("annualized_volatility_pct") is not None:
            summary_parts.append(
                f"按历史日度收益估算的年化波动率约为 {_format_pct(key_metrics.get('annualized_volatility_pct'))}，"
                "波动水平可作为短期风险参考。"
            )
        period_perf = key_metrics.get("period_performance", {})
        if period_perf:
            perf_text = "、".join(f"{k}: {_format_pct(v)}" for k, v in period_perf.items())
            summary_parts.append(f"阶段表现参考：{perf_text}。")
        ma = key_metrics.get("moving_averages", {})
        if ma:
            ma_text = "、".join(f"{k}={_format_num(v)}" for k, v in ma.items())
            summary_parts.append(f"轻量技术指标显示均线水平为：{ma_text}。")

    if market_context:
        notes = market_context.get("notes_cn") or []
        if notes:
            summary_parts.append("市场背景：" + "；".join(notes) + "。")
        snapshot_brief = market_context.get("market_snapshot_brief") or []
        if snapshot_brief:
            brief_text = "；".join(
                f"{item.get('name') or item.get('symbol')}日涨跌幅{_format_pct(item.get('daily_change_pct'))}"
                for item in snapshot_brief[:3]
            )
            summary_parts.append(f"主要指数概览：{brief_text}。")

    risk_warnings = [
        "行情数据可能存在延迟，盘中与盘后价格表现可能快速变化。",
        "单一阶段涨跌和技术指标不能替代基本面、财报与估值分析。",
        "以上内容仅供参考，不构成任何投资建议。",
    ]

    return {
        "status": payload.get("status", "success"),
        "query": query,
        "resolved_symbol": symbol,
        "company_name": company_name,
        "market_data": market_data,
        "key_metrics": key_metrics,
        "market_context": market_context,
        "analysis_summary_cn": "\n".join(summary_parts) if summary_parts else "已返回结构化行情数据，请结合风险提示审慎参考。",
        "risk_warnings_cn": risk_warnings,
        "data_timestamp": market_data.get("data_timestamp") or payload.get("data_timestamp"),
        "data_source": market_data.get("data_source") or payload.get("data_source"),
        "notes": payload.get("notes", []),
    }
