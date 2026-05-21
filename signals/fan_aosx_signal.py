# signals/fan_aosx_signal.py
"""FanAOSXSignal：粉丝投稿策略「凹树缩量回踩」（ep18）。

原始条件（通达信公式）翻译为 Python 向量化实现：
- 均线分层发散 (FS1/FS2)：MA5/MA10>1.013，MA10/MA20>1.010
- 完整多头排列 (DUOTOU_PAILIE)：MA5>MA10>MA20>MA60
- 60日线拐头向上 (MA60_TOU)：MA60>MA60[-3] AND MA60>MA60[-1]
- 趋势持续向上 (MA10_UP)：MA10>MA10[-1] AND MA10>MA20 AND MA20>MA20[-1]
- 标准阴线 (YIN_XIAN)：收<开 AND 实体>全幅20%
- 严格缩量 (SHOULIANG)：V<VOL5*0.9 AND V<V[-1]
- 精准回踩10日线 (CAI_10)：L>=MA10*0.995 AND C>MA10
- 涨停基因 (HAS_ZT)：20日内有涨停
- 大盘风控 (DA_PAN)：上证综指日跌幅>-0.6%
- 规避高位 (GAO_WEI)：C/MA60<1.25
- 仅主板 (IS_MAIN_BOARD)：sh.60xxx or sz.00xxx
- 首次信号 (XG)：今日满足 AND 昨日不满足

出场：SymmetricTargetExit(±3%)
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Dict, List, Optional

import pandas as pd

from signals import SignalResult


@dataclass
class FanAOSXResult(SignalResult):
    """粉丝策略信号结果。"""
    ma10: float = 0.0
    ma60: float = 0.0
    close: float = 0.0


class FanAOSXSignal:
    """凹树缩量回踩策略信号（ep18 粉丝投稿）。"""

    MARKET_CAP_MIN_B = 5.0      # 主板有涨停基因的股一般市值不会极小
    MARKET_CAP_MAX_B = 10000.0  # 粉丝策略无市值上限
    SIGNAL_TYPE = "FAN_AOSX"

    # DA_PAN 阈值（上证综指单日跌幅，超过则不发信号）
    DA_PAN_THRESHOLD = -0.6

    def __init__(self) -> None:
        self._enriched: Optional[pd.DataFrame] = None
        self._enriched_id: Optional[int] = None
        self._index_pct: Dict[str, float] = {}
        self._index_loaded: bool = False

    # ── 懒加载上证综指 ────────────────────────────────────────────────────────

    def _load_index(self) -> None:
        if self._index_loaded:
            return
        try:
            from data.bao_fetcher import BaoFetcher
            bars = BaoFetcher().get_index_bars("sh.000001", "2021-01-01", "2025-12-31")
            pct_series = bars["close"].pct_change() * 100
            for ts, p in pct_series.items():
                if not pd.isna(p):
                    key = ts.strftime("%Y-%m-%d") if hasattr(ts, "strftime") else str(ts)[:10]
                    self._index_pct[key] = float(p)
        except Exception:
            pass  # 加载失败时不施加 DA_PAN 过滤
        self._index_loaded = True

    # ── 预计算（缓存同一 daily_bars 对象）────────────────────────────────────

    def _enrich(self, daily_bars: pd.DataFrame) -> pd.DataFrame:
        """对主板股票预计算所有滚动指标，同一 daily_bars 对象只跑一次。"""
        bars_id = id(daily_bars)
        if self._enriched_id == bars_id and self._enriched is not None:
            return self._enriched

        if daily_bars.empty or "code" not in daily_bars.columns:
            self._enriched    = pd.DataFrame()
            self._enriched_id = bars_id
            return self._enriched

        # 主板过滤：sh.60xxx（不含 sh.688xxx） or sz.00xxx
        mask = (
            (daily_bars["code"].str.startswith("sh.60") & ~daily_bars["code"].str.startswith("sh.688")) |
            daily_bars["code"].str.startswith("sz.00")
        )
        df = daily_bars[mask].copy()
        df = df.sort_values(["code", "date"]).reset_index(drop=True)

        # ── 滚动均线 ──────────────────────────────────────────────────────────
        df["_ma5"]  = df.groupby("code")["close"].transform(
            lambda s: s.rolling(5,  min_periods=5).mean()
        )
        df["_ma10"] = df.groupby("code")["close"].transform(
            lambda s: s.rolling(10, min_periods=10).mean()
        )
        df["_ma20"] = df.groupby("code")["close"].transform(
            lambda s: s.rolling(20, min_periods=20).mean()
        )
        df["_ma60"] = df.groupby("code")["close"].transform(
            lambda s: s.rolling(60, min_periods=60).mean()
        )
        df["_vol5"] = df.groupby("code")["volume"].transform(
            lambda s: s.rolling(5, min_periods=5).mean()
        )

        # ── 前期均线（用于趋势判断）──────────────────────────────────────────
        df["_ma10_1"] = df.groupby("code")["_ma10"].transform(lambda s: s.shift(1))
        df["_ma20_1"] = df.groupby("code")["_ma20"].transform(lambda s: s.shift(1))
        df["_ma60_1"] = df.groupby("code")["_ma60"].transform(lambda s: s.shift(1))
        df["_ma60_3"] = df.groupby("code")["_ma60"].transform(lambda s: s.shift(3))
        df["_vol_1"]  = df.groupby("code")["volume"].transform(lambda s: s.shift(1))

        # ── 涨停基因：主板 pctChg>=9.5 AND 收=最高 AND 开<收 ───────────────
        df["_zt"] = (
            (df["pctChg"] >= 9.5) &
            (df["close"] == df["high"]) &
            (df["open"] < df["close"])
        )
        df["_has_zt"] = df.groupby("code")["_zt"].transform(
            lambda s: s.rolling(20, min_periods=1).sum() >= 1
        )

        # ── 合并所有条件（不含 DA_PAN）───────────────────────────────────────
        # 数据充足性：MA60 存在才有效
        h_ok = df["_ma60"].notna() & df["_ma10_1"].notna() & df["_ma60_3"].notna()

        # FS1/FS2：均线分层发散
        c_fs1 = df["_ma5"] / df["_ma10"] > 1.013
        c_fs2 = df["_ma10"] / df["_ma20"] > 1.010

        # 完整多头排列
        c_duotou = (
            (df["_ma5"]  > df["_ma10"]) &
            (df["_ma10"] > df["_ma20"]) &
            (df["_ma20"] > df["_ma60"])
        )

        # 60日线拐头向上
        c_ma60_tou = (df["_ma60"] > df["_ma60_3"]) & (df["_ma60"] > df["_ma60_1"])

        # 10日线趋势持续向上
        c_ma10_up = (
            (df["_ma10"] > df["_ma10_1"]) &
            (df["_ma10"] > df["_ma20"]) &
            (df["_ma20"] > df["_ma20_1"])
        )

        # 标准阴线：收<开 AND 实体>全幅20%
        body = df["open"] - df["close"]   # 阴线时 body > 0
        full = df["high"] - df["low"]
        c_yin_xian = (df["close"] < df["open"]) & (body > full * 0.2)

        # 严格缩量
        c_shouliang = (df["volume"] < df["_vol5"] * 0.9) & (df["volume"] < df["_vol_1"])

        # 精准回踩10日线
        c_cai_10 = (df["low"] >= df["_ma10"] * 0.995) & (df["close"] > df["_ma10"])

        # 涨停基因
        c_has_zt = df["_has_zt"]

        # 规避高位
        c_gao_wei = df["close"] / df["_ma60"] < 1.25

        # 非 ST，正常交易
        c_trading = df["tradestatus"] == "1"
        c_not_st  = df["isST"] == "0"

        df["_aosx"] = (
            h_ok & c_trading & c_not_st &
            c_fs1 & c_fs2 & c_duotou & c_ma60_tou &
            c_ma10_up & c_yin_xian & c_shouliang &
            c_cai_10 & c_has_zt & c_gao_wei
        ).fillna(False)

        # 首次信号：今日满足 AND 昨日不满足
        prev_aosx = df.groupby("code")["_aosx"].transform(
            lambda s: s.shift(1)
        ).infer_objects(copy=False).fillna(False).astype(bool)
        df["_xg"] = df["_aosx"] & (~prev_aosx)

        self._enriched    = df
        self._enriched_id = bars_id
        return df

    # ── 主接口 ────────────────────────────────────────────────────────────────

    def compute(
        self,
        query_date: date,
        daily_bars: pd.DataFrame,
    ) -> List[FanAOSXResult]:
        self._load_index()

        query_str = query_date.strftime("%Y-%m-%d")

        # DA_PAN：大盘当日跌超 0.6% 则不发信号
        index_chg = self._index_pct.get(query_str, 0.0)
        if index_chg <= self.DA_PAN_THRESHOLD:
            return []

        df = self._enrich(daily_bars)
        if df.empty or "_xg" not in df.columns:
            return []

        today = df[(df["date"] == query_str) & df["_xg"]].copy()

        if today.empty:
            return []

        results = []
        for _, row in today.iterrows():
            ma10 = float(row.get("_ma10", 0))
            ma60 = float(row.get("_ma60", 0))
            close = float(row.get("close", 0))
            results.append(FanAOSXResult(
                code=row["code"],
                signal_type=self.SIGNAL_TYPE,
                score=round(close / ma10 - 1, 4) if ma10 > 0 else 0.0,  # 偏离10日线幅度作为评分
                query_date=query_date,
                ma10=round(ma10, 3),
                ma60=round(ma60, 3),
                close=round(close, 3),
            ))

        # 按偏离10日线幅度升序排列（越近越好）
        return sorted(results, key=lambda r: abs(r.score))
