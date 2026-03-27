# tests/backtest/test_engine.py
from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from backtest import BacktestResult
from backtest.engine import BacktestEngine
from signals import SignalResult
from tests.backtest.conftest import make_exit_min1_bars, make_exit_min5_bars


QUERY_DATE_1 = date(2025, 3, 3)
QUERY_DATE_2 = date(2025, 3, 4)


def make_signal(code: str = "000001.XSHE", sig_type: str = "A") -> SignalResult:
    return SignalResult(code=code, signal_type=sig_type, score=0.8, query_date=QUERY_DATE_1)


class TestBacktestEngine:

    def _make_engine(self, params):
        return BacktestEngine(params)

    def _make_data_fn(self, code: str):
        """返回平淡无奇的分钟数据（不触发任何出场条件）。"""
        def data_fn(c, d):
            min1 = make_exit_min1_bars(c, d, closes=[100.5] * 236)
            min5 = make_exit_min5_bars(c, d)
            return min1, min5
        return data_fn

    def test_run_returns_backtest_result(self, sample_params):
        """引擎跑通两个交易日，返回 BacktestResult 结构正确。"""
        engine = self._make_engine(sample_params)
        trading_days = [QUERY_DATE_1, QUERY_DATE_2]

        def signal_fn(d):
            if d == QUERY_DATE_1:
                return [make_signal()]
            return []

        result = engine.run(
            start_date=QUERY_DATE_1,
            end_date=QUERY_DATE_2,
            trading_days=trading_days,
            signal_fn=signal_fn,
            intraday_filter_fn=lambda codes, d: codes,
            market_regime_fn=lambda d: "NORMAL",
            data_fn=self._make_data_fn("000001.XSHE"),
            prev_close_fn=lambda code, d: 100.0,
            daily_bar_fn=lambda code, d: pd.Series({"open": 100.0, "close": 100.5, "is_limit_down": False}),
        )

        assert isinstance(result, BacktestResult)
        assert isinstance(result.daily_nav, pd.Series)
        assert len(result.daily_nav) == 2
        assert result.daily_nav.iloc[0] == pytest.approx(1.0, rel=0.01)

    def test_paused_regime_skips_opening(self, sample_params):
        """市场状态 PAUSED 时不开仓。"""
        engine = self._make_engine(sample_params)
        trading_days = [QUERY_DATE_1]

        result = engine.run(
            start_date=QUERY_DATE_1,
            end_date=QUERY_DATE_1,
            trading_days=trading_days,
            signal_fn=lambda d: [make_signal()],
            intraday_filter_fn=lambda codes, d: codes,
            market_regime_fn=lambda d: "PAUSED",
            data_fn=self._make_data_fn("000001.XSHE"),
            prev_close_fn=lambda code, d: 100.0,
            daily_bar_fn=lambda code, d: pd.Series({"open": 100.0, "close": 100.5, "is_limit_down": False}),
        )

        assert len(result.trades) == 0
