# backtest/multi_hold_nav.py
"""多持仓期 NAV 曲线计算工具。

从 BacktestResult.trades 出发，按不同持仓天数重新计算收益，
生成 Chart.js 所需的 series_data / labels / year_breaks。
"""
from __future__ import annotations

import json
import numpy as np
import pandas as pd
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from backtest import TradeRecord

OVERALL_START = "2022-01-01"
OVERALL_END   = "2024-12-31"

NAV_COLORS: dict[int, str] = {
    1:  "#FF6500",
    5:  "#5E5CE6",
    10: "#30D158",
    20: "#FF9F0A",
}


def compute_nav_from_trades(
    trades: list["TradeRecord"],
    bars: pd.DataFrame,
    trading_days: list,
    hold_days: int,
) -> tuple[list[str], list[float]]:
    """用 trades 中的 buy_date/code 重算指定持仓天数的 NAV 曲线。

    每个买入日：把当天所有信号的平均毛收益驱动 NAV，无信号则持平。
    NAV 从 0% 起始。
    返回 (range_days_iso, nav_pct_list)。
    """
    open_idx    = bars.set_index(["date", "code"])["open"]
    day_list    = [d.isoformat() for d in trading_days]
    day_idx_map = {d: i for i, d in enumerate(day_list)}

    daily_returns: dict[str, list[float]] = {}
    for trade in trades:
        buy_iso  = trade.buy_date.isoformat()
        buy_idx  = day_idx_map.get(buy_iso)
        if buy_idx is None:
            continue
        sell_idx = buy_idx + hold_days
        if sell_idx >= len(day_list):
            continue
        try:
            buy_p  = float(open_idx.loc[(day_list[buy_idx],  trade.code)])
            sell_p = float(open_idx.loc[(day_list[sell_idx], trade.code)])
        except KeyError:
            continue
        if buy_p <= 0 or sell_p <= 0:
            continue
        r = (sell_p - buy_p) / buy_p
        daily_returns.setdefault(buy_iso, []).append(r)

    range_days = [d for d in day_list if OVERALL_START <= d <= OVERALL_END]
    nav = 1.0
    nav_pct: list[float] = []
    for d in range_days:
        if d in daily_returns:
            avg_r = float(np.mean(daily_returns[d]))
            nav  *= (1 + avg_r)
        nav_pct.append(round((nav - 1) * 100, 2))

    return range_days, nav_pct


def make_chart_labels(range_days: list[str]) -> list[str]:
    """稀疏标签：1月显示年份，其余奇数月显示月份，其余留空。"""
    labels: list[str] = [""] * len(range_days)
    seen: set = set()
    for i, d in enumerate(range_days):
        year  = int(d[:4])
        month = int(d[5:7])
        key   = (year, month)
        if key in seen:
            continue
        if month == 1:
            labels[i] = f"{year}年"
            seen.add(key)
        elif month % 2 == 1:
            labels[i] = f"{month}月"
            seen.add(key)
    return labels


def make_year_breaks(range_days: list[str]) -> str:
    """返回年份背景色带 JSON 字符串供 Chart.js 插件使用。"""
    year_colors = {
        "2022": "rgba(255,59,48,0.05)",
        "2023": "rgba(142,142,147,0.06)",
        "2024": "rgba(48,209,88,0.05)",
    }
    breaks = []
    for year, color in year_colors.items():
        days_in_year = [d for d in range_days if d.startswith(year)]
        if not days_in_year:
            continue
        breaks.append({
            "start": range_days.index(days_in_year[0]),
            "end":   range_days.index(days_in_year[-1]) + 1,
            "color": color,
            "label": year,
        })
    return json.dumps(breaks)
