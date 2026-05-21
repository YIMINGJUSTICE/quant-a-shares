# signals/fan_atr_signal.py
"""FanATRSignal：粉丝投稿策略「ATR 通道下影阴线洗盘买点」（ep18 第二条）。

原始条件（通达信公式）翻译为 Python：
- 通道构件：中轴=(H+L)/2 ± 2日ATR → 上轨 VAR4 / 下轨 VAR5
- 跟踪支撑线 VAR8（SuperTrend 风格）：基于上轨连续上升的起点和3日上轨最低值
- 突破事件 VAR10：在一个"轨道周期"内首次出现 COND1（收盘上穿 VAR8）
- 跌破事件 VAR12：突破以来下轨抬升的最高值被收盘价跌破
- COND2 触发：
    · 跌破事件刚发生（CROSS(VAR11, VAR12)）
    · 收盘 < 前3日最低（创短期新低）
    · 阴线 + 收盘≠最低 + 收盘相对位置 ∈ [3%, 30%]（下影阴线，下探回升）
    · 18日均线向上 + 站稳 MA18 × 1.004
- 主板过滤：sh.60xxx（不含科创板 688）/ sz.00xxx

粉丝默认：当日尾盘买入（entry_basis="today_close"），次日开盘卖出。
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import List, Optional

import numpy as np
import pandas as pd

from signals import SignalResult


# ── 通达信公式辅助函数 ────────────────────────────────────────────────────────

def _barslast(cond: np.ndarray) -> np.ndarray:
    """到上一次 cond=True 的距离；从未发生过返回 i+1（保守大数）。"""
    n = len(cond)
    out = np.zeros(n, dtype=np.int64)
    last = -1
    for i in range(n):
        if cond[i]:
            last = i
            out[i] = 0
        elif last >= 0:
            out[i] = i - last
        else:
            out[i] = i + 1
    return out


def _cross(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """A 上穿 B：昨日 A<=B 且 今日 A>B。"""
    out = np.zeros(len(a), dtype=bool)
    if len(a) > 1:
        prev_a, prev_b = a[:-1], b[:-1]
        valid = ~(np.isnan(prev_a) | np.isnan(prev_b) | np.isnan(a[1:]) | np.isnan(b[1:]))
        out[1:] = valid & (prev_a <= prev_b) & (a[1:] > b[1:])
    return out


def _ref_by(arr: np.ndarray, lookback: np.ndarray) -> np.ndarray:
    """逐行往前看 lookback[i] 位取 arr 值；越界为 NaN。"""
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    for i in range(n):
        j = i - int(lookback[i])
        if 0 <= j < n:
            out[i] = arr[j]
    return out


def _hhv_varlen(arr: np.ndarray, lookback: np.ndarray) -> np.ndarray:
    """逐行回看 lookback[i]+1 个 bar 的 arr 最大值。"""
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    for i in range(n):
        L = int(lookback[i]) + 1
        start = max(0, i - L + 1)
        window = arr[start:i + 1]
        if window.size > 0 and not np.all(np.isnan(window)):
            out[i] = np.nanmax(window)
    return out


def _count_varlen(cond: np.ndarray, lookback: np.ndarray) -> np.ndarray:
    """逐行回看 lookback[i] 个 bar 内 cond=True 的次数。"""
    n = len(cond)
    out = np.zeros(n, dtype=np.int64)
    cum = np.concatenate([[0], np.cumsum(cond.astype(np.int64))])
    for i in range(n):
        L = int(lookback[i])
        start = max(0, i - L + 1)
        out[i] = cum[i + 1] - cum[start]
    return out


# ── 信号结果 ──────────────────────────────────────────────────────────────────

@dataclass
class FanATRResult(SignalResult):
    """ATR 通道下影阴线策略信号结果。"""
    upper: float = 0.0
    lower: float = 0.0
    ma18: float = 0.0


# ── 主体 ──────────────────────────────────────────────────────────────────────

class FanATRSignal:
    """ATR 通道下影阴线洗盘买点（ep18 粉丝投稿第二条）。"""

    MARKET_CAP_MIN_B = 5.0
    MARKET_CAP_MAX_B = 10000.0
    SIGNAL_TYPE = "FAN_ATR"

    def __init__(self) -> None:
        self._enriched: Optional[pd.DataFrame] = None
        self._enriched_id: Optional[int] = None

    # ── 单只股票的状态机计算 ─────────────────────────────────────────────────

    def _compute_per_stock(self, g: pd.DataFrame) -> pd.DataFrame:
        """对单只股票按时间序列计算所有 VAR 和 COND2。"""
        g = g.sort_values("date").reset_index(drop=True)
        n = len(g)
        if n < 25:  # MA18 + 余量
            g["_cond2"] = False
            return g

        close = g["close"].to_numpy(dtype=np.float64)
        open_ = g["open"].to_numpy(dtype=np.float64)
        high = g["high"].to_numpy(dtype=np.float64)
        low = g["low"].to_numpy(dtype=np.float64)

        # VAR1: 昨收
        var1 = np.concatenate([[np.nan], close[:-1]])
        # VAR2: 中轴 (H+L)/2
        var2 = (high + low) / 2
        # VAR3: 2日 ATR（基于 True Range）
        tr1 = high - low
        tr2 = np.abs(var1 - high)
        tr3 = np.abs(var1 - low)
        tr = np.nanmax(np.vstack([tr1, tr2, tr3]), axis=0)
        var3 = pd.Series(tr).rolling(2, min_periods=2).mean().to_numpy()
        # VAR4 / VAR5: 上下轨
        var4 = var2 + var3
        var5 = var2 - var3

        # VAR6: 上轨连续上升起点 = REF(VAR4, BARSLAST(VAR4<=REF(VAR4,1)))
        var4_prev = np.concatenate([[np.nan], var4[:-1]])
        not_rising = (~np.isnan(var4_prev)) & (var4 <= var4_prev)
        bl_not_rising = _barslast(not_rising)
        var6 = _ref_by(var4, bl_not_rising)

        # VAR7: 3日上轨最低
        var7 = pd.Series(var4).rolling(3, min_periods=3).min().to_numpy()

        # VAR8: 跟踪支撑线
        var6_prev = np.concatenate([[np.nan], var6[:-1]])
        var7_prev = np.concatenate([[np.nan], var7[:-1]])
        # cond_a: VAR7 变了 AND VAR6<VAR6_prev
        cond_a = (~np.isnan(var7_prev)) & (var7 != var7_prev) & \
                 (~np.isnan(var6_prev)) & (var6 < var6_prev)
        cond_b = var6 == var7
        var8 = np.where(cond_a, var6, np.where(cond_b, var6, var7))

        # VAR9: BARSLAST(CROSS(0.5, VAR4==VAR8)) + 1
        # CROSS(0.5, X) where X=(VAR4==VAR8 为 0/1) → 等价于 X 昨日=1 且 今日=0
        eq_v4_v8 = (~np.isnan(var4)) & (~np.isnan(var8)) & (var4 == var8)
        eq_prev = np.concatenate([[False], eq_v4_v8[:-1]])
        leave_eq = eq_prev & (~eq_v4_v8)
        var9 = _barslast(leave_eq) + 1

        # COND1: CROSS(C, VAR8) OR (CROSS(C, REF(VAR8,2)) AND VAR4>VAR8)
        cross_c_v8 = _cross(close, var8)
        var8_ref2 = np.concatenate([[np.nan, np.nan], var8[:-2]])
        cross_c_v8_ref2 = _cross(close, var8_ref2)
        v4_gt_v8 = (~np.isnan(var4)) & (~np.isnan(var8)) & (var4 > var8)
        cond1 = cross_c_v8 | (cross_c_v8_ref2 & v4_gt_v8)

        # VAR10: CROSS(COUNT(COND1, VAR9), 0.5) → 一个轨道周期内首次 COND1
        count_arr = _count_varlen(cond1, var9).astype(np.float64)
        var10 = _cross(count_arr, np.full(n, 0.5))

        # VAR11: BARSLAST(VAR10)
        var11 = _barslast(var10)

        # VAR12: BARSLAST(CROSS(HHV(VAR5, VAR11+1), C))
        hhv5 = _hhv_varlen(var5, var11)  # VAR11+1 → 这里给 +1 直接处理在 _hhv_varlen 里
        cross_below = _cross(hhv5, close)
        var12 = _barslast(cross_below)

        # VAR13 / VAR14: MA18 + 站稳趋势
        var13 = pd.Series(close).rolling(18, min_periods=18).mean().to_numpy()
        var13_prev = np.concatenate([[np.nan], var13[:-1]])
        var14 = (~np.isnan(var13)) & (~np.isnan(var13_prev)) & \
                (close >= var13 * 1.004) & (var13 >= var13_prev)

        # VAR15: 阴线时收盘在当日的相对位置；非阴线为 0
        yin = close < open_
        hl = high - low
        with np.errstate(divide="ignore", invalid="ignore"):
            ratio = np.where(hl > 0, (close - low) / hl, 0.0)
        var15 = np.where(yin, ratio, 0.0)

        # CROSS(VAR11, VAR12)：跌破事件刚发生那一天
        cond_cross = _cross(var11.astype(np.float64), var12.astype(np.float64))

        # Guard：必须先发生过 VAR10（突破事件），否则 BARSLAST 为"从未"语义
        # 会让 CROSS(VAR11, VAR12) 产生伪触发
        var10_ever = np.cumsum(var10.astype(np.int64)) >= 1

        # 收盘 < REF(LLV(L,3),1)：跌破前 3 日最低
        llv3 = pd.Series(low).rolling(3, min_periods=3).min().to_numpy()
        llv3_prev = np.concatenate([[np.nan], llv3[:-1]])
        cond_new_low = (~np.isnan(llv3_prev)) & (close / llv3_prev < 1)

        cond2 = (
            cond_cross
            & var10_ever
            & cond_new_low
            & yin
            & (close != low)
            & var14
            & (var15 >= 0.03)
            & (var15 <= 0.3)
        )

        g["_upper"] = var4
        g["_lower"] = var5
        g["_ma18"] = var13
        g["_cond2"] = cond2
        return g

    # ── 预计算（缓存同一 daily_bars 对象）────────────────────────────────────

    def _enrich(self, daily_bars: pd.DataFrame) -> pd.DataFrame:
        bars_id = id(daily_bars)
        if self._enriched_id == bars_id and self._enriched is not None:
            return self._enriched

        if daily_bars.empty or "code" not in daily_bars.columns:
            self._enriched = pd.DataFrame()
            self._enriched_id = bars_id
            return self._enriched

        # 主板过滤
        mask = (
            (daily_bars["code"].str.startswith("sh.60") &
             ~daily_bars["code"].str.startswith("sh.688"))
            | daily_bars["code"].str.startswith("sz.00")
        )
        df = daily_bars[mask].copy()
        df = df.sort_values(["code", "date"]).reset_index(drop=True)

        # 逐股票计算状态机
        df = df.groupby("code", group_keys=False).apply(
            self._compute_per_stock, include_groups=True
        )

        # 正常交易 + 非 ST 过滤
        df["_tradable"] = (df["tradestatus"] == "1") & (df["isST"] == "0")

        self._enriched = df
        self._enriched_id = bars_id
        return df

    # ── 主接口 ────────────────────────────────────────────────────────────────

    def compute(
        self,
        query_date: date,
        daily_bars: pd.DataFrame,
    ) -> List[FanATRResult]:
        df = self._enrich(daily_bars)
        if df.empty or "_cond2" not in df.columns:
            return []

        query_str = query_date.strftime("%Y-%m-%d")
        today = df[(df["date"] == query_str) & df["_cond2"] & df["_tradable"]].copy()
        if today.empty:
            return []

        results: List[FanATRResult] = []
        for _, row in today.iterrows():
            upper = float(row.get("_upper", 0))
            lower = float(row.get("_lower", 0))
            ma18 = float(row.get("_ma18", 0))
            close = float(row.get("close", 0))
            results.append(FanATRResult(
                code=row["code"],
                signal_type=self.SIGNAL_TYPE,
                # 评分：收盘距 MA18 的偏离度（越贴近越好，方向偏多）
                score=round(close / ma18 - 1, 4) if ma18 > 0 else 0.0,
                query_date=query_date,
                upper=round(upper, 3),
                lower=round(lower, 3),
                ma18=round(ma18, 3),
            ))

        # 按贴近 MA18 程度排序（绝对偏离小的优先）
        return sorted(results, key=lambda r: abs(r.score))
