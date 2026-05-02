# analytics/path_analysis.py
"""买入后路径分析模块（compute 函数）。

对每笔交易向前追踪 N 个交易日的 high/low，计算：
  - 最大上涨空间 (max_up)
  - 最大下跌空间 (max_dd)
  - 是否先下跌再反弹 (dd_first)
"""
from __future__ import annotations

from datetime import date
from typing import List

import pandas as pd


def compute(trades, trading_days: List[date], bars_by_date: dict, window: int = 20) -> dict | None:
    """计算买入后 window 个交易日的路径统计，返回 dict。

    Returns None 如果 trades 为空。

    返回字段：
      n                 — 有效交易笔数
      up_median         — 最大上涨中位数（小数，非百分比）
      dd_median         — 最大回撤中位数（负数）
      dd_lt3_pct        — 先跌超 3% 的交易占比
      dd_lt5_pct        — 先跌超 5% 的交易占比
      dd_first_pct      — 最低点先于最高点出现的占比（先跌后涨）
      stuck_pct         — 持续下跌股：最大涨<2%且最大跌>5%
      up_gt5_pct        — 最大涨幅>5% 的交易占比
    """
    if not trades:
        return None

    day_index = {d: i for i, d in enumerate(trading_days)}
    records = []

    for t in trades:
        idx = day_index.get(t.buy_date)
        if idx is None or t.buy_price <= 0:
            continue
        future_days = trading_days[idx: idx + window]

        highs, lows = [], []
        for d in future_days:
            day_df = bars_by_date.get(d.strftime("%Y-%m-%d"))
            if day_df is not None and t.code in day_df.index:
                r = day_df.loc[t.code]
                highs.append(float(r["high"]))
                lows.append(float(r["low"]))

        if not highs:
            continue

        max_high = max(highs)
        min_low  = min(lows)
        max_up   = (max_high - t.buy_price) / t.buy_price
        max_dd   = (min_low  - t.buy_price) / t.buy_price

        argmin = next(i for i, v in enumerate(lows)  if v == min_low)
        argmax = next(i for i, v in enumerate(highs) if v == max_high)
        dd_first = argmin < argmax

        records.append((max_up, max_dd, dd_first))

    if not records:
        return None

    n   = len(records)
    ups = pd.Series([r[0] for r in records])
    dds = pd.Series([r[1] for r in records])

    dd_first_n = sum(r[2] for r in records)
    stuck_n    = sum(1 for (up, dd, _) in records if up < 0.02 and dd < -0.05)

    return {
        "n":            n,
        "up_median":    float(ups.median()),
        "dd_median":    float(dds.median()),
        "dd_lt3_pct":   float((dds < -0.03).mean()),
        "dd_lt5_pct":   float((dds < -0.05).mean()),
        "dd_first_pct": dd_first_n / n,
        "stuck_pct":    stuck_n / n,
        "up_gt5_pct":   float((ups > 0.05).mean()),
    }
