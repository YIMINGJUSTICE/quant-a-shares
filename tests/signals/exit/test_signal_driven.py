"""SignalDrivenExit 单元测试。覆盖 check 校验 + MACD 死叉真假叉条件矩阵 + NaN 安全。"""
from dataclasses import dataclass

import numpy as np
import pandas as pd
import pytest

from signals.exit.signal_driven import SignalDrivenExit


@dataclass
class FakePosition:
    hold_days: int = 5  # 任意值，SignalDrivenExit 不读 position


def make_row(dif=None, dea=None, dif_prev=None, dea_prev=None):
    """构造一个 today_row，缺省值用 np.nan。"""
    return pd.Series({
        "_dif": np.nan if dif is None else dif,
        "_dea": np.nan if dea is None else dea,
        "_dif_prev": np.nan if dif_prev is None else dif_prev,
        "_dea_prev": np.nan if dea_prev is None else dea_prev,
    })


class TestConstruction:
    def test_valid_check(self):
        e = SignalDrivenExit(check="dif_cross_below_dea")
        assert e.check == "dif_cross_below_dea"

    def test_unsupported_check_raises(self):
        with pytest.raises(ValueError, match="unknown check"):
            SignalDrivenExit(check="ma_cross_below")  # 未在 MVP SUPPORTED_CHECKS

    def test_typo_check_raises(self):
        with pytest.raises(ValueError, match="unknown check"):
            SignalDrivenExit(check="dif_below_dea")  # 漏字


class TestMACDDeathCross:
    """check='dif_cross_below_dea' 的真假叉条件矩阵。

    死叉定义：T-1 日 DIF >= DEA（在 DEA 上方），T 日 DIF < DEA（下穿）
    """

    @pytest.fixture
    def signal(self):
        return SignalDrivenExit(check="dif_cross_below_dea")

    @pytest.fixture
    def position(self):
        return FakePosition()

    def test_true_death_cross(self, signal, position):
        """昨日上方 → 今日下方 = 死叉触发。"""
        row = make_row(dif=0.5, dea=1.0, dif_prev=1.2, dea_prev=1.0)
        result = signal.should_exit(position, row)
        assert result.should_exit is True
        assert result.reason == "dif_cross_below_dea"
        assert result.price_basis == "next_open"

    def test_boundary_dif_prev_equals_dea_prev(self, signal, position):
        """昨日 DIF == DEA（恰好接触），今日 DIF < DEA：算死叉（>= 是 inclusive）。"""
        row = make_row(dif=0.5, dea=1.0, dif_prev=1.0, dea_prev=1.0)
        result = signal.should_exit(position, row)
        assert result.should_exit is True

    def test_no_cross_both_days_above(self, signal, position):
        """两天都 DIF > DEA，无死叉。"""
        row = make_row(dif=1.5, dea=1.0, dif_prev=1.2, dea_prev=1.0)
        result = signal.should_exit(position, row)
        assert result.should_exit is False

    def test_no_cross_both_days_below(self, signal, position):
        """两天都 DIF < DEA，无死叉（已经在下方）。"""
        row = make_row(dif=0.3, dea=1.0, dif_prev=0.5, dea_prev=1.0)
        result = signal.should_exit(position, row)
        assert result.should_exit is False

    def test_no_cross_today_equals(self, signal, position):
        """今日 DIF == DEA（恰好接触但未下穿），不算死叉。"""
        row = make_row(dif=1.0, dea=1.0, dif_prev=1.2, dea_prev=1.0)
        result = signal.should_exit(position, row)
        assert result.should_exit is False

    def test_reverse_golden_cross(self, signal, position):
        """金叉（下方上穿）不是死叉。"""
        row = make_row(dif=1.5, dea=1.0, dif_prev=0.5, dea_prev=1.0)
        result = signal.should_exit(position, row)
        assert result.should_exit is False

    def test_nan_dif_today_no_exit(self, signal, position):
        """NaN 安全：今日 DIF 是 NaN（数据缺失），不触发出场。"""
        row = make_row(dif=None, dea=1.0, dif_prev=1.2, dea_prev=1.0)
        result = signal.should_exit(position, row)
        assert result.should_exit is False

    def test_nan_dif_prev_no_exit(self, signal, position):
        """NaN 安全：昨日 DIF 是 NaN（开仓初期），不触发出场。"""
        row = make_row(dif=0.5, dea=1.0, dif_prev=None, dea_prev=1.0)
        result = signal.should_exit(position, row)
        assert result.should_exit is False

    def test_missing_columns_no_exit(self, signal, position):
        """容错：today_row 完全缺这些列（如错误调用），不触发出场。"""
        row = pd.Series({"date": "2024-01-01", "close": 100.0})
        result = signal.should_exit(position, row)
        assert result.should_exit is False
