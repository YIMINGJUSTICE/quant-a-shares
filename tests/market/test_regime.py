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


def test_hysteresis_worsening_is_immediate(filter):
    """变差立即生效：NORMAL→PAUSED 无需等待。"""
    idx = pd.date_range("2024-01-02", periods=3, freq="B")
    raw = pd.Series(["NORMAL", "PAUSED", "NORMAL"], index=idx)
    result = filter.apply_hysteresis(raw, recovery_reduced_days=3, recovery_normal_days=5)
    assert result.iloc[0] == "NORMAL"
    assert result.iloc[1] == "PAUSED"


def test_hysteresis_recovery_interrupted_resets_counter(filter):
    """从 PAUSED 恢复到 REDUCED 中途中断，计数器应重置。"""
    idx = pd.date_range("2024-01-02", periods=7, freq="B")
    # 2天REDUCED → 1天PAUSED（中断）→ 3天REDUCED（重新开始）
    raw = pd.Series(
        ["PAUSED", "REDUCED", "REDUCED", "PAUSED", "REDUCED", "REDUCED", "REDUCED"],
        index=idx,
    )
    result = filter.apply_hysteresis(raw, recovery_reduced_days=3, recovery_normal_days=5)
    # 中断前（第3天，累计2天）不应恢复
    assert result.iloc[2] == "PAUSED"
    # 第4天重新变差
    assert result.iloc[3] == "PAUSED"
    # 重新累计：第5/6/7天连续3天REDUCED，第7天恢复
    assert result.iloc[6] == "REDUCED"


def test_hysteresis_recovery_to_normal_requires_5_days(filter):
    """从 REDUCED 恢复到 NORMAL 需要连续5天，第5天本身即恢复。"""
    idx = pd.date_range("2024-01-02", periods=7, freq="B")
    # idx 0: REDUCED（当前状态），idx 1-6: 连续6天 raw=NORMAL
    raw = pd.Series(
        ["REDUCED", "NORMAL", "NORMAL", "NORMAL", "NORMAL", "NORMAL", "NORMAL"],
        index=idx,
    )
    result = filter.apply_hysteresis(raw, recovery_reduced_days=3, recovery_normal_days=5)
    # 前4天不满足5天
    assert result.iloc[1] == "REDUCED"
    assert result.iloc[4] == "REDUCED"
    # 第5天（连续5天NORMAL）恢复
    assert result.iloc[5] == "NORMAL"
    assert result.iloc[6] == "NORMAL"


def test_hysteresis_no_skip_paused_to_normal(filter):
    """PAUSED 不能直接跳到 NORMAL，必须先经过 REDUCED（3天）再到 NORMAL（5天）。"""
    idx = pd.date_range("2024-01-02", periods=10, freq="B")
    # 全部10天 raw=NORMAL，但从 PAUSED 出发
    raw = pd.Series(["PAUSED"] + ["NORMAL"] * 9, index=idx)
    result = filter.apply_hysteresis(raw, recovery_reduced_days=3, recovery_normal_days=5)
    # 第1~3天：累计3天≥REDUCED，第3天恢复到 REDUCED
    assert result.iloc[3] == "REDUCED"
    # 之后需要再连续5天 NORMAL 才能到 NORMAL
    # 从 idx=4 开始重新计数（已切换到 REDUCED，目标变为 NORMAL）
    # idx=4,5,6,7,8 → 5天，第8天恢复 NORMAL
    assert result.iloc[8] == "NORMAL"


def test_hysteresis_empty_series(filter):
    """空 Series 应返回空 Series，不抛出异常。"""
    empty = pd.Series([], index=pd.DatetimeIndex([]), dtype=str)
    result = filter.apply_hysteresis(empty)
    assert len(result) == 0


def test_hysteresis_single_element(filter):
    """单元素 Series 应直接返回原状态。"""
    idx = pd.date_range("2024-01-02", periods=1, freq="B")
    raw = pd.Series(["REDUCED"], index=idx)
    result = filter.apply_hysteresis(raw)
    assert result.iloc[0] == "REDUCED"


def test_compute_returns_valid_series(filter, benchmark_bars):
    """compute 应返回含合法状态值的 Series，index 是输入的子集。"""
    result = filter.compute(benchmark_bars)
    assert isinstance(result, pd.Series)
    assert result.isin(["NORMAL", "REDUCED", "PAUSED"]).all()
    assert result.index.isin(benchmark_bars.index).all()


def test_compute_raises_on_missing_close_column(filter):
    """输入 DataFrame 缺少 close 列时，应抛出 ValueError。"""
    bad_df = pd.DataFrame(
        {"open": [100.0, 101.0]},
        index=pd.date_range("2024-01-02", periods=2, freq="B"),
    )
    with pytest.raises(ValueError, match="close"):
        filter.compute(bad_df)


def test_compute_raises_on_insufficient_data(filter):
    """数据不足120天时，应抛出 ValueError。"""
    short_bars = pd.DataFrame(
        {"close": [100.0] * 50},
        index=pd.date_range("2024-01-02", periods=50, freq="B"),
    )
    with pytest.raises(ValueError, match="数据不足"):
        filter.compute(short_bars)
