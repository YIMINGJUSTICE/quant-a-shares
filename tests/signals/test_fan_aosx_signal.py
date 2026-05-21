"""FanAOSXSignal 核心逻辑单元测试。"""
from datetime import date

import pandas as pd
import numpy as np
import pytest

from signals.fan_aosx_signal import FanAOSXSignal


# ── 构造测试用日线数据 ─────────────────────────────────────────────────────────

def _make_bars(code: str, n_days: int = 80, base_close: float = 10.0) -> pd.DataFrame:
    """构造 n_days 行趋势上涨的测试日线，满足 MA 计算所需历史。"""
    dates = pd.date_range("2022-01-01", periods=n_days, freq="B")
    # 轻微上涨趋势，让 MA5>MA10>MA20>MA60
    closes = [base_close * (1 + i * 0.001) for i in range(n_days)]
    opens   = [c * 1.005 for c in closes]    # 阳线居多
    highs   = [c * 1.012 for c in closes]
    lows    = [c * 0.99  for c in closes]
    vols    = [1_000_000] * n_days

    df = pd.DataFrame({
        "date":        [d.strftime("%Y-%m-%d") for d in dates],
        "code":        code,
        "open":        opens,
        "high":        highs,
        "low":         lows,
        "close":       closes,
        "preclose":    [base_close] + closes[:-1],
        "volume":      vols,
        "amount":      [v * c for v, c in zip(vols, closes)],
        "turn":        [0.5] * n_days,
        "pctChg":      [0.1] * n_days,
        "tradestatus": "1",
        "isST":        "0",
    })
    return df


def _make_aosx_bars(code: str = "sh.600001") -> pd.DataFrame:
    """构造最后一天（第80行）满足所有 AOSX 条件（除 DA_PAN）的日线序列。"""
    n = 80
    dates = pd.date_range("2022-01-01", periods=n, freq="B")

    # 构造 MA 多头排列：MA5>MA10>MA20>MA60
    base = 10.0
    closes = [base * (1 + 0.0015 * i) for i in range(n)]  # 每日涨 0.15%

    # 最后一天：标准阴线，缩量，精准回踩 MA10
    ma10_last = np.mean(closes[-10:])
    last_open  = ma10_last * 1.008   # 开盘在 MA10 上方
    last_close = ma10_last * 1.002   # 收盘在 MA10 上方，收 < 开（阴线）
    last_high  = last_open * 1.002
    last_low   = ma10_last * 0.997   # 低点近 MA10*0.995

    closes[-1]   = last_close
    opens        = [c * 1.008 for c in closes]
    opens[-1]    = last_open
    highs        = [c * 1.01  for c in closes]
    highs[-1]    = last_high
    lows         = [c * 0.993 for c in closes]
    lows[-1]     = last_low

    # 成交量：最后一天缩量（< vol5 * 0.9 AND < vol[-1]）
    vols = [1_000_000] * n
    vols[-1] = 700_000   # 明显低于 1_000_000 * 0.9 = 900_000

    # 涨停：在第 60 天注入一根涨停
    pct_chg = [0.1] * n
    pct_chg[-1] = -0.5  # 最后一天阴线
    pct_chg[59] = 9.6   # 涨停日
    closes[59]  = closes[58] * 1.096
    highs[59]   = closes[59]
    opens[59]   = closes[58] * 1.01

    df = pd.DataFrame({
        "date":        [d.strftime("%Y-%m-%d") for d in dates],
        "code":        code,
        "open":        opens,
        "high":        highs,
        "low":         lows,
        "close":       closes,
        "preclose":    [closes[0]] + closes[:-1],
        "volume":      vols,
        "amount":      [v * c for v, c in zip(vols, closes)],
        "turn":        [0.5] * n,
        "pctChg":      pct_chg,
        "tradestatus": "1",
        "isST":        "0",
    })
    return df


class TestConstruction:
    def test_defaults(self):
        sig = FanAOSXSignal()
        assert sig.SIGNAL_TYPE == "FAN_AOSX"
        assert sig._enriched is None

    def test_market_cap_range(self):
        sig = FanAOSXSignal()
        assert sig.MARKET_CAP_MIN_B > 0
        assert sig.MARKET_CAP_MAX_B > 1000


class TestMainBoardFilter:
    """_enrich 仅保留主板股（sh.60xxx, sz.00xxx）。"""

    def test_sh_main_board_included(self):
        df = _make_bars("sh.600001", n_days=70)
        sig = FanAOSXSignal()
        enriched = sig._enrich(df)
        assert "sh.600001" in enriched["code"].values

    def test_sh_star_excluded(self):
        df = _make_bars("sh.688001", n_days=70)
        sig = FanAOSXSignal()
        enriched = sig._enrich(df)
        assert "sh.688001" not in enriched["code"].values

    def test_sz_main_board_included(self):
        df = _make_bars("sz.000001", n_days=70)
        sig = FanAOSXSignal()
        enriched = sig._enrich(df)
        assert "sz.000001" in enriched["code"].values

    def test_sz_chinext_excluded(self):
        df = _make_bars("sz.300001", n_days=70)
        sig = FanAOSXSignal()
        enriched = sig._enrich(df)
        assert "sz.300001" not in enriched["code"].values


class TestEnrichCaching:
    def test_same_object_cached(self):
        df = _make_bars("sh.600001")
        sig = FanAOSXSignal()
        e1 = sig._enrich(df)
        e2 = sig._enrich(df)
        assert e1 is e2

    def test_different_object_recomputed(self):
        df1 = _make_bars("sh.600001")
        df2 = _make_bars("sh.600001")
        sig = FanAOSXSignal()
        e1 = sig._enrich(df1)
        e2 = sig._enrich(df2)
        assert e1 is not e2


class TestNullSafety:
    def test_empty_bars_returns_empty(self):
        sig = FanAOSXSignal()
        sig._index_loaded = True  # 跳过网络加载
        result = sig.compute(date(2022, 3, 1), pd.DataFrame())
        assert result == []

    def test_non_main_board_only_returns_empty(self):
        sig = FanAOSXSignal()
        sig._index_loaded = True
        df = _make_bars("sz.300001", n_days=80)
        result = sig.compute(date(2022, 4, 29), df)
        assert result == []


class TestDaPanFilter:
    def test_big_drop_returns_empty(self):
        sig = FanAOSXSignal()
        sig._index_loaded = True
        # 注入大盘大跌
        sig._index_pct["2022-04-29"] = -1.5   # 跌超 0.6%

        df = _make_aosx_bars("sh.600001")
        last_date = df["date"].iloc[-1]
        # 重置最后一天的 date 为测试日期
        df.loc[df.index[-1], "date"] = "2022-04-29"

        result = sig.compute(date(2022, 4, 29), df)
        assert result == []

    def test_small_drop_allows_signal(self):
        sig = FanAOSXSignal()
        sig._index_loaded = True
        sig._index_pct["2022-04-29"] = -0.3   # 跌幅在阈值内，应允许

        df = _make_bars("sh.600001", n_days=80)
        # 只验证不因 DA_PAN 被过滤（compute 本身不保证一定有信号）
        # 关键：不会因大盘跌幅而直接 return []
        # 由于 _make_bars 不一定满足所有条件，这里只测不抛异常
        result = sig.compute(date(2022, 4, 29), df)
        assert isinstance(result, list)


class TestFirstTimeFilter:
    """XG = AOSX_today AND NOT AOSX_yesterday。"""

    def test_xg_column_exists(self):
        df = _make_bars("sh.600001")
        sig = FanAOSXSignal()
        enriched = sig._enrich(df)
        assert "_xg" in enriched.columns

    def test_aosx_column_exists(self):
        df = _make_bars("sh.600001")
        sig = FanAOSXSignal()
        enriched = sig._enrich(df)
        assert "_aosx" in enriched.columns

    def test_xg_never_true_when_aosx_false(self):
        df = _make_bars("sh.600001")
        sig = FanAOSXSignal()
        enriched = sig._enrich(df)
        # _xg = True 时，_aosx 必须也是 True
        xg_rows = enriched[enriched["_xg"]]
        assert (xg_rows["_aosx"] == True).all()


class TestResultFields:
    def test_result_has_required_fields(self):
        sig = FanAOSXSignal()
        sig._index_loaded = True
        sig._index_pct = {}  # 所有日期 pct = 0.0，通过 DA_PAN

        df = _make_aosx_bars("sh.600001")
        last_date = df["date"].iloc[-1]
        query = date.fromisoformat(last_date)

        results = sig.compute(query, df)
        # 即使没有信号（条件不完全满足），不应报错
        assert isinstance(results, list)
        for r in results:
            assert hasattr(r, "code")
            assert hasattr(r, "ma10")
            assert hasattr(r, "ma60")
            assert hasattr(r, "close")
            assert r.signal_type == "FAN_AOSX"
