"""测试 FactorBase 抽象基类。"""
import pytest
import pandas as pd
import numpy as np
from signals.factors.base import FactorBase


# --- DummyFactor 实现 ---

class DummyFactor(FactorBase):
    @property
    def factor_names(self) -> list[str]:
        return ["dummy_score"]

    def compute(self, daily_bars: pd.DataFrame) -> pd.DataFrame:
        df = daily_bars.copy()
        result = pd.DataFrame({
            "date": df["date"].values,
            "code": df["code"].values,
            "dummy_score": df["close"].values / 100,
        })
        return result.set_index(["date", "code"])[self.factor_names]


# --- Fixture ---

@pytest.fixture
def daily_bars() -> pd.DataFrame:
    """5天 × 3只股票的标准 daily_bars。"""
    dates = pd.date_range("2024-01-02", periods=5, freq="B")
    codes = ["000001.SZ", "000002.SZ", "600000.SH"]
    rng = np.random.default_rng(0)

    rows = []
    for d in dates:
        for code in codes:
            close = float(rng.uniform(10, 100))
            rows.append({
                "date": d.strftime("%Y-%m-%d"),
                "code": code,
                "open": close * 0.99,
                "high": close * 1.01,
                "low": close * 0.98,
                "close": close,
                "volume": 1_000_000,
                "turn": 0.5,
                "pctChg": 0.0,
                "preclose": close * 0.99,
                "tradestatus": 1,
                "isST": 0,
            })
    return pd.DataFrame(rows)


# --- 测试 ---

def test_factor_names(daily_bars):
    factor = DummyFactor()
    assert factor.factor_names == ["dummy_score"]


def test_compute_returns_multiindex(daily_bars):
    factor = DummyFactor()
    result = factor.compute(daily_bars)
    assert isinstance(result.index, pd.MultiIndex), "输出索引应为 MultiIndex"
    assert result.index.names == ["date", "code"]


def test_compute_correct_columns(daily_bars):
    factor = DummyFactor()
    result = factor.compute(daily_bars)
    assert list(result.columns) == ["dummy_score"]


def test_compute_correct_shape(daily_bars):
    """5天 × 3只股票 = 15行。"""
    factor = DummyFactor()
    result = factor.compute(daily_bars)
    assert result.shape == (15, 1), f"期望 (15, 1)，实际 {result.shape}"


def test_cannot_instantiate_abstract():
    """FactorBase 本身不可实例化。"""
    with pytest.raises(TypeError):
        FactorBase()  # type: ignore
