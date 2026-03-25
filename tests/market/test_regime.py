import pytest
import pandas as pd
import numpy as np
from market.regime import MarketRegimeFilter


@pytest.fixture
def filter():
    return MarketRegimeFilter()


@pytest.fixture
def benchmark_bars():
    """生成150个交易日的沪深300模拟日线数据（MA120需至少120行）。"""
    dates = pd.date_range("2024-01-02", periods=150, freq="B")
    np.random.seed(42)
    prices = 3500.0 * np.cumprod(1 + np.random.normal(0.0003, 0.01, 150))
    return pd.DataFrame({"close": prices}, index=dates)


def test_compute_scores_returns_dataframe(filter, benchmark_bars):
    """compute_scores 应返回含四列的 DataFrame。"""
    result = filter.compute_scores(benchmark_bars)
    assert isinstance(result, pd.DataFrame)
    for col in ["trend_score", "momentum_score", "volatility_score", "total_score"]:
        assert col in result.columns, f"缺少列: {col}"


def test_scores_values_are_valid(filter, benchmark_bars):
    """每列得分只能是 -1 / 0 / +1（total 是三者之和）。"""
    result = filter.compute_scores(benchmark_bars).dropna()
    for col in ["trend_score", "momentum_score", "volatility_score"]:
        assert result[col].isin([-1, 0, 1]).all(), f"{col} 包含非法值"
    assert result["total_score"].between(-3, 3).all()


def test_trend_score_above_ma120(filter):
    """价格明显高于120日均线（>+3%）时，trend_score 应为 +1。"""
    dates = pd.date_range("2024-01-02", periods=121, freq="B")
    prices = [100.0] * 120 + [105.0]  # 高于均线5%
    bars = pd.DataFrame({"close": prices}, index=dates)
    result = filter.compute_scores(bars).dropna()
    assert result.iloc[-1]["trend_score"] == 1


def test_trend_score_below_ma120(filter):
    """价格明显低于120日均线（<-3%）时，trend_score 应为 -1。"""
    dates = pd.date_range("2024-01-02", periods=121, freq="B")
    prices = [100.0] * 120 + [85.0]  # 低于均线15%
    bars = pd.DataFrame({"close": prices}, index=dates)
    result = filter.compute_scores(bars).dropna()
    assert result.iloc[-1]["trend_score"] == -1


def test_trend_score_neutral_band(filter):
    """价格在均线±3%区间内，trend_score 应为 0。"""
    dates = pd.date_range("2024-01-02", periods=121, freq="B")
    prices = [100.0] * 121  # 与均线完全相同，ratio=0，在中性区间
    bars = pd.DataFrame({"close": prices}, index=dates)
    result = filter.compute_scores(bars).dropna()
    assert result.iloc[-1]["trend_score"] == 0


def test_momentum_score_strong(filter):
    """近10日涨幅 > -3% 时，momentum_score 应为 +1。"""
    dates = pd.date_range("2024-01-02", periods=130, freq="B")
    prices = [100.0] * 120 + [101.0, 102.0, 101.5, 102.0, 101.0,
                               102.5, 103.0, 102.0, 103.0, 102.0]
    bars = pd.DataFrame({"close": prices}, index=dates)
    result = filter.compute_scores(bars).dropna()
    assert result.iloc[-1]["momentum_score"] == 1


def test_volatility_score_low(filter):
    """近20日年化波动率极低（<15%）时，volatility_score 应为 +1。"""
    dates = pd.date_range("2024-01-02", periods=150, freq="B")
    prices = 100.0 * (1 + 0.0001) ** np.arange(150)  # 极小波动，接近0%
    bars = pd.DataFrame({"close": prices}, index=dates)
    result = filter.compute_scores(bars).dropna()
    assert result.iloc[-1]["volatility_score"] == 1


def test_momentum_score_bear(filter):
    """近10日跌幅 < -7% 时，momentum_score 应为 -1。"""
    dates = pd.date_range("2024-01-02", periods=130, freq="B")
    # 最后10日: 从100跌到90，约-10%
    prices = [100.0] * 120 + [100.0, 99.0, 98.0, 97.0, 96.0,
                               94.0, 93.0, 92.0, 91.0, 90.0]
    bars = pd.DataFrame({"close": prices}, index=dates)
    result = filter.compute_scores(bars).dropna()
    assert result.iloc[-1]["momentum_score"] == -1


def test_volatility_score_high(filter):
    """近20日年化波动率极高（>25%）时，volatility_score 应为 -1。"""
    dates = pd.date_range("2024-01-02", periods=150, freq="B")
    np.random.seed(0)
    # 每日±3%波动，年化约 0.03 * sqrt(252) ≈ 47%，远高于25%
    returns = np.random.choice([-0.03, 0.03], size=150)
    prices = 100.0 * np.cumprod(1 + returns)
    bars = pd.DataFrame({"close": prices}, index=dates)
    result = filter.compute_scores(bars).dropna()
    assert result.iloc[-1]["volatility_score"] == -1


def test_raw_regime_mapping(filter):
    """验证三档映射规则：总分+3→NORMAL, 0→REDUCED, -3→PAUSED。"""
    idx = pd.date_range("2024-01-02", periods=3, freq="B")
    scores = pd.DataFrame({
        "trend_score": pd.array([1, 0, -1], dtype="Int64"),
        "momentum_score": pd.array([1, 0, -1], dtype="Int64"),
        "volatility_score": pd.array([1, 0, -1], dtype="Int64"),
        "total_score": pd.array([3, 0, -3], dtype="Int64"),
    }, index=idx)
    raw = filter.scores_to_raw_regime(scores)
    assert raw.iloc[0] == "NORMAL"
    assert raw.iloc[1] == "REDUCED"
    assert raw.iloc[2] == "PAUSED"


def test_raw_regime_boundary(filter):
    """边界值测试：total_score=+1→NORMAL，-1→PAUSED。"""
    idx = pd.date_range("2024-01-02", periods=2, freq="B")
    scores = pd.DataFrame({
        "trend_score": pd.array([1, -1], dtype="Int64"),
        "momentum_score": pd.array([0, 0], dtype="Int64"),
        "volatility_score": pd.array([0, 0], dtype="Int64"),
        "total_score": pd.array([1, -1], dtype="Int64"),
    }, index=idx)
    raw = filter.scores_to_raw_regime(scores)
    assert raw.iloc[0] == "NORMAL"
    assert raw.iloc[1] == "PAUSED"


def test_raw_regime_all_values_valid(filter, benchmark_bars):
    """compute_scores + scores_to_raw_regime 管道：输出值必须合法。"""
    scores = filter.compute_scores(benchmark_bars).dropna()
    raw = filter.scores_to_raw_regime(scores)
    assert raw.isin(["NORMAL", "REDUCED", "PAUSED"]).all()
