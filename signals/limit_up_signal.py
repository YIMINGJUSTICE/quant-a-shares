# signals/limit_up_signal.py
"""
LimitUpSignal：涨停次日买入策略信号。

T 日收盘后调用 compute()，找出当日第一板涨停股。
"第一板"：T 日涨停，T-1 日未涨停（排除连板，只测单板次日效应）。

买入逻辑：涨停 = 市场强烈认可 → T+1 惯性延续？
          T+1 实际上是流动性枯竭后的高开低走？

条件执行顺序（尽早排除）：
  1(停牌) → 2(ST) → 3(涨停 pctChg>=9.5%) → 4(第一板) → 5(市值)
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import List

import pandas as pd

from signals import SignalResult


@dataclass
class LimitUpSignalResult(SignalResult):
    """LimitUpSignal 的输出，含市值和打板买入价。"""
    market_cap_b: float = 0.0
    buy_price: float    = 0.0  # 涨停价 = preclose * 1.10，引擎打板模式使用


class LimitUpSignal:
    """
    涨停次日买入信号（无状态，可重复调用）。

    只选当日第一板涨停股（前一日未涨停），排除连续涨停。
    测试命题：涨停后次日是惯性延续还是情绪退潮？

    使用方式：
        signal = LimitUpSignal()
        results = signal.compute(query_date, daily_bars)

    daily_bars 格式同 EODSignal。
    预计算加速：daily_bars 含 _prev_pctchg 列时走快速路径。
    """

    MARKET_CAP_MIN_B   = 50.0   # 流通市值下限（亿元）
    MARKET_CAP_MAX_B   = 500.0  # 流通市值上限（亿元）
    LIMIT_UP_RATE      = 0.10   # 主板涨停幅度（10%）
    LIMIT_UP_THRESHOLD = 9.5    # 打板触发阈值（%），high >= preclose*1.10 的近似检测

    def compute(
        self,
        query_date: date,
        daily_bars: pd.DataFrame,
    ) -> List[LimitUpSignalResult]:
        """
        计算 query_date 当日第一板涨停股票。

        Args:
            query_date:  信号日期（当日收盘后调用）
            daily_bars:  含 query_date 当日及之前至少 2 个交易日的日线数据

        Returns:
            通过全部条件的 LimitUpSignalResult 列表，按 market_cap_b 降序排列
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

        # 条件3：盘中触达涨停价（high >= preclose * 1.10）
        # 包含封板和炸板，代表打板挂单可能成交的场景
        today = today[today["preclose"] > 0]
        if today.empty:
            return []
        limit_up_price = today["preclose"] * (1 + self.LIMIT_UP_RATE)
        today = today[today["high"] >= limit_up_price]
        if today.empty:
            return []

        # 条件4：第一板（前一日未涨停）
        today = self._filter_first_board(today, daily_bars, query_str)
        if today.empty:
            return []

        # 条件5：市值过滤（turn > 0 防除零）
        today = today[today["turn"] > 0]
        if today.empty:
            return []
        today["market_cap_b"]   = today["amount"] * 100 / today["turn"] / 1e8
        today["_limit_up_price"] = today["preclose"] * (1 + self.LIMIT_UP_RATE)
        today = today[
            (today["market_cap_b"] >= self.MARKET_CAP_MIN_B) &
            (today["market_cap_b"] <= self.MARKET_CAP_MAX_B)
        ]

        results = [
            LimitUpSignalResult(
                code=row["code"],
                signal_type="LIMITUP",
                score=1.0,
                query_date=query_date,
                market_cap_b=round(float(row["market_cap_b"]), 2),
                buy_price=round(float(row["_limit_up_price"]), 2),
            )
            for _, row in today.iterrows()
        ]
        return sorted(results, key=lambda r: r.market_cap_b, reverse=True)

    # ── 私有辅助方法 ──────────────────────────────────────────────────

    def _filter_first_board(
        self,
        today: pd.DataFrame,
        all_bars: pd.DataFrame,
        query_str: str,
    ) -> pd.DataFrame:
        """保留前一日未涨停的股票（第一板）。

        快速路径：若 daily_bars 已预计算 _prev_pctchg 列，向量化过滤。
        慢速路径：逐股从历史数据查前一日 pctChg（单元测试 fallback）。
        """
        if "_prev_pctchg" in today.columns:
            # 前一日有数据 且 前一日未涨停
            mask = (
                today["_prev_pctchg"].notna() &
                (today["_prev_pctchg"] < self.LIMIT_UP_THRESHOLD)
            )
            return today[mask]

        # 慢速路径
        codes_in_today = set(today["code"].tolist())
        hist = all_bars[
            all_bars["code"].isin(codes_in_today) &
            (all_bars["date"] < query_str)
        ]
        prev_pctchg = (
            hist.sort_values("date")
            .groupby("code")["pctChg"]
            .last()
        )
        valid_codes = [
            code for code in codes_in_today
            if code in prev_pctchg.index and
               prev_pctchg[code] < self.LIMIT_UP_THRESHOLD
        ]
        return today[today["code"].isin(valid_codes)]
