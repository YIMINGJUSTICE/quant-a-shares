# signals/oversold_signal.py
"""
OversoldSignal：连续3日超跌反弹策略信号。

T 日收盘后调用 compute()，选出连续3个交易日每日跌幅均超过 1.5% 的股票。

逻辑：
  连跌3天 → 短期严重超卖 → T+1开盘买入赌反弹
  「连跌必反」是散户最深的执念，这里用数据验证它到底有没有效。

与其他信号的区别：
  不做趋势，不看量能，只看「是否连续重挫」。
  刻意保持条件简单，以便验证「超跌反弹」这个最原始的逻辑。

条件执行顺序：
  1(停牌) → 2(ST) → 3(今日跌幅) → 4(T-1跌幅) → 5(T-2跌幅) → 6(非跌停保护)
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import List

import pandas as pd

from signals import SignalResult


@dataclass
class OversoldSignalResult(SignalResult):
    """OversoldSignal 的输出。"""
    consec_decline_pct: float = 0.0  # 三日累计跌幅（记录用）


class OversoldSignal:
    """
    连续超跌信号（无状态，可重复调用）。

    连续3个交易日每日跌幅均超过 DECLINE_THRESHOLD，且当日非跌停。
    买入：T+1开盘，持有5个交易日后卖出（hold_days=5）。

    使用方式：
        signal = OversoldSignal()
        results = signal.compute(query_date, daily_bars)

    快速路径：daily_bars 含预计算列 _prev_pctchg（T-1）和 _pctchg_lag2（T-2）。
    慢速路径：逐股查历史数据（单元测试 fallback）。
    """

    DECLINE_THRESHOLD = -1.5   # 每日最小跌幅（%），必须跌超此值才算"明显下跌"
    LIMIT_DOWN_GUARD  = -9.5   # 当日跌幅下限（%）：排除跌停股（无法正常买入）
    MARKET_CAP_MIN_B  = 50.0   # 流通市值下限（亿）：保证基础流动性
    MARKET_CAP_MAX_B  = 1000.0 # 流通市值上限（亿）：覆盖中大盘

    def compute(
        self,
        query_date: date,
        daily_bars: pd.DataFrame,
    ) -> List[OversoldSignalResult]:
        """
        计算 query_date 当日满足连续3日超跌条件的股票。

        Returns:
            通过全部条件的 OversoldSignalResult 列表，按三日累计跌幅升序（跌得最惨在前）
        """
        query_str = query_date.strftime("%Y-%m-%d")

        today = daily_bars[daily_bars["date"] == query_str].copy()
        if today.empty:
            return []

        # 条件1：非停牌
        today = today[today["tradestatus"] == "1"]
        if today.empty:
            return []

        # 条件2：非ST
        today = today[today["isST"] == "0"]
        if today.empty:
            return []

        # 条件3：今日（T日）跌幅在 [-9.5%, -1.5%)
        today = today[
            (today["pctChg"] <= self.DECLINE_THRESHOLD) &
            (today["pctChg"] > self.LIMIT_DOWN_GUARD)
        ]
        if today.empty:
            return []

        # 条件4+5：T-1日 和 T-2日 跌幅均 < -1.5%
        today = self._filter_consecutive_decline(today, daily_bars, query_str)
        if today.empty:
            return []

        # 市值过滤（turn > 0 由停牌过滤保证）
        today = today[today["turn"] > 0]
        if today.empty:
            return []
        today["market_cap_b"] = today["amount"] * 100 / today["turn"] / 1e8
        today = today[
            (today["market_cap_b"] >= self.MARKET_CAP_MIN_B) &
            (today["market_cap_b"] <= self.MARKET_CAP_MAX_B)
        ]

        results = []
        for _, row in today.iterrows():
            # 三日累计跌幅（近似，用于排序）
            lag1 = float(row.get("_prev_pctchg", 0) or 0)
            lag2 = float(row.get("_pctchg_lag2", 0) or 0)
            consec = float(row["pctChg"]) + lag1 + lag2
            results.append(OversoldSignalResult(
                code=row["code"],
                signal_type="OVERSOLD",
                score=1.0,
                query_date=query_date,
                consec_decline_pct=round(consec, 2),
            ))

        # 按三日累计跌幅升序（最惨在前，最超卖的股票优先）
        return sorted(results, key=lambda r: r.consec_decline_pct)

    # ── 私有辅助方法 ──────────────────────────────────────────────────

    def _filter_consecutive_decline(
        self,
        today: pd.DataFrame,
        all_bars: pd.DataFrame,
        query_str: str,
    ) -> pd.DataFrame:
        """保留 T-1日 和 T-2日 pctChg 均 < DECLINE_THRESHOLD 的股票。

        快速路径：daily_bars 含预计算列 _prev_pctchg（T-1）和 _pctchg_lag2（T-2）。
        慢速路径：逐股从历史数据取最近2日数据。
        """
        if "_prev_pctchg" in today.columns and "_pctchg_lag2" in today.columns:
            mask = (
                today["_prev_pctchg"].notna() &
                today["_pctchg_lag2"].notna() &
                (today["_prev_pctchg"] <= self.DECLINE_THRESHOLD) &
                (today["_pctchg_lag2"] <= self.DECLINE_THRESHOLD)
            )
            return today[mask]

        # 慢速路径（单元测试 fallback）
        codes_in_today = set(today["code"].tolist())
        hist = (
            all_bars[
                all_bars["code"].isin(codes_in_today) &
                (all_bars["date"] < query_str) &
                (all_bars["tradestatus"] == "1")
            ]
            .sort_values("date")
        )

        valid_codes = []
        for code, grp in hist.groupby("code"):
            tail = grp.tail(2)
            if len(tail) < 2:
                continue
            pctchg_vals = tail["pctChg"].tolist()
            # tail[-1] = T-1，tail[-2] = T-2
            if (pctchg_vals[-1] <= self.DECLINE_THRESHOLD and
                    pctchg_vals[-2] <= self.DECLINE_THRESHOLD):
                valid_codes.append(code)

        return today[today["code"].isin(valid_codes)]
