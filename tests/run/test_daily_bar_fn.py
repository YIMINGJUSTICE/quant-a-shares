"""回归测试：_make_daily_bar_fn 必须返回完整 row（含预计算列）。

锁住 2026-05-20 修复的结构性 bug：旧实现只返回 open/high/low/close/is_limit_down
5 个字段，导致信号驱动型 ExitSignal（死叉/RSI/ATR）读不到 _dif/_dea/_rsi_14/_atr_14
预计算列，should_exit 永远 NaN-fallback 返回 False，整个 ExitSignal 基建从未生效。

这个 bug 漏网的根因：所有 ExitSignal 单元测试都直接 mock 完整 today_row，
覆盖不到真实 pipeline 闭包只喂 5 字段的行为。本测试针对真实工厂函数。
"""
from datetime import date

import pandas as pd
import pytest

from run.run_strategy import _make_daily_bar_fn


def _make_day_df():
    """构造含预计算列的当日截面（set_index code，模拟 _bars_by_date 的 value）。"""
    df = pd.DataFrame({
        "code": ["sh.600000", "sh.600001"],
        "open": [10.0, 20.0],
        "high": [10.5, 20.5],
        "low":  [9.8, 19.8],
        "close": [10.2, 20.2],
        "_dif": [0.15, -0.05],
        "_dea": [0.10, 0.02],
        "_dif_prev": [0.08, 0.03],
        "_dea_prev": [0.11, 0.01],
        "_rsi_14": [72.5, 45.0],
        "_atr_14": [0.35, 0.60],
    }).set_index("code")
    return df


class TestReturnsFullRow:
    def setup_method(self):
        self.bars_by_date = {"2024-01-02": _make_day_df()}
        self.fn = _make_daily_bar_fn(self.bars_by_date)

    def test_includes_macd_columns(self):
        row = self.fn("sh.600000", date(2024, 1, 2))
        for col in ("_dif", "_dea", "_dif_prev", "_dea_prev"):
            assert col in row.index, f"缺少预计算列 {col}"
        assert row["_dif"] == pytest.approx(0.15)
        assert row["_dea"] == pytest.approx(0.10)

    def test_includes_rsi_column(self):
        row = self.fn("sh.600000", date(2024, 1, 2))
        assert "_rsi_14" in row.index
        assert row["_rsi_14"] == pytest.approx(72.5)

    def test_includes_atr_column(self):
        row = self.fn("sh.600000", date(2024, 1, 2))
        assert "_atr_14" in row.index
        assert row["_atr_14"] == pytest.approx(0.35)

    def test_includes_ohlc(self):
        row = self.fn("sh.600000", date(2024, 1, 2))
        assert row["open"] == pytest.approx(10.0)
        assert row["close"] == pytest.approx(10.2)

    def test_appends_is_limit_down_when_absent(self):
        row = self.fn("sh.600000", date(2024, 1, 2))
        assert "is_limit_down" in row.index
        assert row["is_limit_down"] is False

    def test_does_not_mutate_source_df(self):
        # daily_bar_fn 用 .copy()，加 is_limit_down 不能污染 _bars_by_date 原表
        self.fn("sh.600000", date(2024, 1, 2))
        assert "is_limit_down" not in self.bars_by_date["2024-01-02"].columns


class TestMissingData:
    def setup_method(self):
        self.fn = _make_daily_bar_fn({"2024-01-02": _make_day_df()})

    def test_missing_date_returns_zero_fallback(self):
        row = self.fn("sh.600000", date(2024, 1, 3))
        assert row["close"] == 0.0
        assert row["is_limit_down"] is False

    def test_missing_code_returns_zero_fallback(self):
        row = self.fn("sh.999999", date(2024, 1, 2))
        assert row["close"] == 0.0
