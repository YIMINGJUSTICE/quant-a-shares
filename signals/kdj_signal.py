# signals/kdj_signal.py
"""
KDJSignal：KDJ超卖金叉买入策略信号。

T 日收盘后调用 compute()，返回当日满足 K 超卖 + K 上穿 D（金叉）的股票列表。

KDJ 参数（标准参数，与散户常用一致）：
  N = 9（RSV 周期）
  M1 = 3（K 平滑因子）
  M2 = 3（D 平滑因子）

  RSV = (Close - Low_9) / (High_9 - Low_9) × 100
  K = 2/3 × K_prev + 1/3 × RSV（初始值50）
  D = 2/3 × D_prev + 1/3 × K（初始值50）
  J = 3K - 2D

  超卖金叉条件：
    1. 昨日 K <= D（金叉前提）
    2. 今日 K > D（金叉确认）
    3. 今日 K < K_OVERSOLD（超卖区内金叉才有意义）

买入：T+1 开盘价
卖出：持有 N 个交易日后开盘卖出（默认5日）
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import List

import pandas as pd

from signals import SignalResult


@dataclass
class KDJSignalResult(SignalResult):
    """KDJSignal 的输出，含 K/D/J 值。"""
    market_cap_b: float = 0.0
    k_value: float = 0.0   # 金叉当日 K 值
    d_value: float = 0.0   # 金叉当日 D 值
    j_value: float = 0.0   # 金叉当日 J 值


class KDJSignal:
    """
    KDJ 超卖金叉信号（无状态，可重复调用）。

    使用方式：
        signal = KDJSignal()
        results = signal.compute(query_date, daily_bars)

    daily_bars 格式同其他信号。
    需包含 query_date 当日及之前至少 20 个交易日的数据（KDJ 稳定所需）。

    快速路径：若 daily_bars 含预计算列 _kdj_k / _kdj_d / _kdj_k_prev / _kdj_d_prev，向量化过滤。
    慢速路径：逐股从历史数据计算 KDJ（单元测试 fallback）。
    """

    N = 9              # RSV 周期
    M1 = 3             # K 平滑因子
    M2 = 3             # D 平滑因子
    K_OVERSOLD = 20.0  # 超卖阈值：K < 20 视为超卖

    MARKET_CAP_MIN_B = 50.0    # 流通市值下限（亿元）
    MARKET_CAP_MAX_B = 500.0   # 流通市值上限（亿元）

    def compute(
        self,
        query_date: date,
        daily_bars: pd.DataFrame,
    ) -> List[KDJSignalResult]:
        """
        计算 query_date 当日满足 KDJ 超卖金叉条件的股票。

        Returns:
            通过全部条件的 KDJSignalResult 列表，按 K 值升序（最超卖的优先）
        """
        query_str = query_date.strftime("%Y-%m-%d")

        # 取当日截面
        today = daily_bars[daily_bars["date"] == query_str].copy()
        if today.empty:
            return []

        # 基础过滤：非停牌、非ST
        today = today[today["tradestatus"] == "1"]
        today = today[today["isST"] == "0"]
        if today.empty:
            return []

        # 不在涨停/跌停
        today = today[today["pctChg"] < 9.5]
        today = today[today["pctChg"] > -9.5]
        if today.empty:
            return []

        # KDJ 超卖金叉过滤
        today = self._filter_kdj_cross(today, daily_bars, query_str)
        if today.empty:
            return []

        # 市值过滤
        today = today[today["turn"] > 0]
        if today.empty:
            return []
        today["market_cap_b"] = today["amount"] * 100 / today["turn"] / 1e8
        today = today[
            (today["market_cap_b"] >= self.MARKET_CAP_MIN_B) &
            (today["market_cap_b"] <= self.MARKET_CAP_MAX_B)
        ]

        results = [
            KDJSignalResult(
                code=row["code"],
                signal_type="KDJ",
                score=float(row.get("_kdj_k", 0.0)),
                query_date=query_date,
                market_cap_b=round(float(row["market_cap_b"]), 2),
                k_value=round(float(row.get("_kdj_k", 0.0)), 2),
                d_value=round(float(row.get("_kdj_d", 0.0)), 2),
                j_value=round(float(row.get("_kdj_j", 0.0)), 2),
            )
            for _, row in today.iterrows()
        ]
        # K 越小 = 越超卖 → 排在前面
        return sorted(results, key=lambda r: r.k_value)

    # ── 私有辅助 ──────────────────────────────────────────────────────────────

    def _filter_kdj_cross(
        self,
        today: pd.DataFrame,
        all_bars: pd.DataFrame,
        query_str: str,
    ) -> pd.DataFrame:
        """保留昨日 K <= D、今日 K > D、且 K < K_OVERSOLD 的股票。

        快速路径：使用 _kdj_k / _kdj_d / _kdj_k_prev / _kdj_d_prev 预计算列。
        慢速路径：逐股计算 KDJ。
        """
        if all(c in today.columns for c in ("_kdj_k", "_kdj_d", "_kdj_k_prev", "_kdj_d_prev")):
            mask = (
                today["_kdj_k"].notna() &
                today["_kdj_d"].notna() &
                today["_kdj_k_prev"].notna() &
                today["_kdj_d_prev"].notna() &
                (today["_kdj_k_prev"] <= today["_kdj_d_prev"]) &  # 昨日 K <= D
                (today["_kdj_k"] > today["_kdj_d"]) &             # 今日 K > D
                (today["_kdj_k"] < self.K_OVERSOLD)                # 超卖区
            )
            return today[mask]

        # 慢速路径：逐股从历史数据计算
        hist = all_bars[all_bars["date"] <= query_str].copy()
        codes = set(today["code"].tolist())

        valid = []
        for code in codes:
            stock = hist[hist["code"] == code].sort_values("date")
            if len(stock) < self.N + 5:
                continue

            k_series, d_series = self._compute_kdj(stock)

            if len(k_series) < 2:
                continue
            k_today = k_series.iloc[-1]
            d_today = d_series.iloc[-1]
            k_prev = k_series.iloc[-2]
            d_prev = d_series.iloc[-2]

            # 超卖金叉：昨日 K<=D，今日 K>D，且 K<20
            if k_prev <= d_prev and k_today > d_today and k_today < self.K_OVERSOLD:
                row = today[today["code"] == code].copy()
                row["_kdj_k"] = k_today
                row["_kdj_d"] = d_today
                row["_kdj_j"] = 3 * k_today - 2 * d_today
                valid.append(row)

        return pd.concat(valid) if valid else pd.DataFrame(columns=today.columns)

    @staticmethod
    def _compute_kdj(stock: pd.DataFrame) -> tuple:
        """计算 KDJ 的 K 和 D 序列。

        Returns:
            (k_series, d_series) 两个 pd.Series，索引与 stock 对齐
        """
        low_n = stock["low"].rolling(9, min_periods=9).min()
        high_n = stock["high"].rolling(9, min_periods=9).max()

        # RSV = (close - low_9) / (high_9 - low_9) * 100
        denom = high_n - low_n
        denom = denom.replace(0, float('nan'))
        rsv = (stock["close"] - low_n) / denom * 100

        # K = 2/3 * K_prev + 1/3 * RSV, D = 2/3 * D_prev + 1/3 * K
        k_vals = []
        d_vals = []
        k_prev = 50.0
        d_prev = 50.0
        for val in rsv:
            if pd.isna(val):
                k_vals.append(float('nan'))
                d_vals.append(float('nan'))
            else:
                k = 2 / 3 * k_prev + 1 / 3 * val
                d = 2 / 3 * d_prev + 1 / 3 * k
                k_vals.append(k)
                d_vals.append(d)
                k_prev = k
                d_prev = d

        k_series = pd.Series(k_vals, index=stock.index)
        d_series = pd.Series(d_vals, index=stock.index)
        return k_series, d_series
