# signals/eod_signal.py
"""
EODSignal：尾盘选股策略信号。

T 日收盘后调用 compute()，返回满足全部条件的股票列表。
条件执行顺序（尽早排除 + 防除零）：
  2→3→4→6→5→8→9→7→10→11→1（市值）
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import List

import pandas as pd

from signals import SignalResult


@dataclass
class EODSignalResult(SignalResult):
    """EODSignal 的输出，扩展 SignalResult，增加市值记录。"""
    market_cap_b: float = 0.0   # 流通市值（亿元），用于回测后分析


class EODSignal:
    """
    尾盘选股信号（无状态，可重复调用）。

    使用方式：
        signal = EODSignal()
        results = signal.compute(query_date, daily_bars)

    daily_bars 格式：
        DataFrame，列：date(str), code, open, high, low, close, preclose,
                       pctChg(%), turn(%), volume, amount(元), tradestatus(str), isST(str)
        必须包含 query_date 当日及之前至少 25 个交易日的数据（MA20 + buffer）。
    """

    # 参数常量
    MARKET_CAP_MIN_B = 50.0    # 流通市值下限（亿元）
    MARKET_CAP_MAX_B = 500.0   # 流通市值上限（亿元）
    PCTCHG_MIN = 2.0           # 涨幅下限（%）
    PCTCHG_MAX = 7.0           # 涨幅上限（%）
    TURN_MIN = 3.0             # 换手率下限（%）
    TURN_MAX = 12.0            # 换手率上限（%）
    VOLUME_RATIO_MIN = 1.5     # 量比下限
    AMPLITUDE_MAX = 0.07       # 振幅上限（小数）
    LIMIT_UP_THRESHOLD = 9.5   # 主板涨停阈值（%）
    RECENT_WINDOW = 20         # 近N日涨停回溯窗口

    def compute(
        self,
        query_date: date,
        daily_bars: pd.DataFrame,
    ) -> List[EODSignalResult]:
        """
        计算 query_date 当日满足全部条件的股票。

        Args:
            query_date:  信号日期（当日收盘后调用）
            daily_bars:  含 query_date 当日及之前至少25个交易日的日线数据

        Returns:
            通过全部条件的 EODSignalResult 列表，按 market_cap_b 降序排列
        """
        query_str = query_date.strftime("%Y-%m-%d")

        # 条件4：非周五（提前排除，无需数据）
        if query_date.weekday() == 4:
            return []

        # 取当日截面数据
        today = daily_bars[daily_bars["date"] == query_str].copy()
        if today.empty:
            return []

        # 条件2：非停牌
        today = today[today["tradestatus"] == "1"]
        if today.empty:
            return []

        # 条件3：非ST
        today = today[today["isST"] == "0"]
        if today.empty:
            return []

        # 条件6：换手率（先过滤，保证后续市值计算 turn > 0）
        today = today[(today["turn"] >= self.TURN_MIN) & (today["turn"] <= self.TURN_MAX)]
        if today.empty:
            return []

        # 条件5：涨幅
        today = today[(today["pctChg"] >= self.PCTCHG_MIN) & (today["pctChg"] <= self.PCTCHG_MAX)]
        if today.empty:
            return []

        # 条件8：振幅（小数单位）
        today = today[today["preclose"] > 0]
        if today.empty:
            return []
        today = today[(today["high"] - today["low"]) / today["preclose"] < self.AMPLITUDE_MAX]
        if today.empty:
            return []

        # 条件9：当日未涨停
        today = today[today["pctChg"] < self.LIMIT_UP_THRESHOLD]
        if today.empty:
            return []

        # 条件7：量比（需历史窗口）
        today = self._filter_volume_ratio(today, daily_bars, query_str)
        if today.empty:
            return []

        # 条件10：MA 多头排列
        today = self._filter_ma_alignment(today, daily_bars, query_str)
        if today.empty:
            return []

        # 条件11：近20日有涨停
        today = self._filter_recent_limit_up(today, daily_bars, query_str)
        if today.empty:
            return []

        # 条件1：市值过滤（turn > 0 已由条件6保证）
        today["market_cap_b"] = today["amount"] * 100 / today["turn"] / 1e8
        today = today[
            (today["market_cap_b"] >= self.MARKET_CAP_MIN_B) &
            (today["market_cap_b"] <= self.MARKET_CAP_MAX_B)
        ]

        results = [
            EODSignalResult(
                code=row["code"],
                signal_type="EOD",
                score=1.0,
                query_date=query_date,
                market_cap_b=round(float(row["market_cap_b"]), 2),
            )
            for _, row in today.iterrows()
        ]
        return sorted(results, key=lambda r: r.market_cap_b, reverse=True)

    # ── 私有辅助方法 ──────────────────────────────────────────────────

    def _filter_volume_ratio(
        self,
        today: pd.DataFrame,
        all_bars: pd.DataFrame,
        query_str: str,
    ) -> pd.DataFrame:
        """过滤量比 > 1.5 的股票（volume / 近5日均量）。"""
        hist = all_bars[all_bars["date"] < query_str].copy()
        vol5 = (
            hist.sort_values("date")
            .groupby("code")["volume"]
            .apply(lambda s: s.tail(5).mean())
        )
        valid_codes = []
        for _, row in today.iterrows():
            code = row["code"]
            avg_vol = vol5.get(code, 0)
            if avg_vol > 0 and row["volume"] / avg_vol > self.VOLUME_RATIO_MIN:
                valid_codes.append(code)
        return today[today["code"].isin(valid_codes)]

    def _filter_ma_alignment(
        self,
        today: pd.DataFrame,
        all_bars: pd.DataFrame,
        query_str: str,
    ) -> pd.DataFrame:
        """过滤 MA5 > MA10 > MA20 的股票。"""
        hist_with_today = all_bars[all_bars["date"] <= query_str]
        codes_in_today = set(today["code"].tolist())

        # 按 code 分组，只处理当日候选股
        grouped = (
            hist_with_today[hist_with_today["code"].isin(codes_in_today)]
            .sort_values("date")
            .groupby("code")["close"]
        )

        valid_codes = []
        for code, prices in grouped:
            tail = prices.tail(25).to_numpy()
            if len(tail) < 20:
                continue
            ma5 = tail[-5:].mean()
            ma10 = tail[-10:].mean()
            ma20 = tail[-20:].mean()
            if ma5 > ma10 > ma20:
                valid_codes.append(code)
        return today[today["code"].isin(valid_codes)]

    def _filter_recent_limit_up(
        self,
        today: pd.DataFrame,
        all_bars: pd.DataFrame,
        query_str: str,
    ) -> pd.DataFrame:
        """过滤近20日有涨停记录的股票（不含当日）。"""
        hist = all_bars[all_bars["date"] < query_str]
        codes_in_today = set(today["code"].tolist())

        grouped = (
            hist[hist["code"].isin(codes_in_today)]
            .sort_values("date")
            .groupby("code")["pctChg"]
        )

        valid_codes = []
        for code, pct_series in grouped:
            recent = pct_series.tail(self.RECENT_WINDOW)
            if (recent >= self.LIMIT_UP_THRESHOLD).any():
                valid_codes.append(code)
        return today[today["code"].isin(valid_codes)]
