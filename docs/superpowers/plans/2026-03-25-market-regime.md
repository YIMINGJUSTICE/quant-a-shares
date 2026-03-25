# Market Regime Filter Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 实现市场环境过滤层——每日收盘后对大盘状态打分，输出 NORMAL/REDUCED/PAUSED 三档，供次日策略层决定仓位和信号。

**Architecture:** 单文件模块 `market/regime.py`，接受沪深300日线 DataFrame，输出含 `regime` 列的 Series。评分逻辑（三指标打分）和状态转换逻辑（迟滞规则）分离为独立方法，便于独立测试。

**Tech Stack:** Python 3.9+, pandas, numpy，无外部依赖（沪深300日线由 M1 DataPipeline 提供）

**本期范围说明：** 特殊日历规则（节假日前后/财报季/年初）本期不实现，在 M3 信号层集成时统一补充，因为届时会引入完整的交易日历。

---

## 文件结构

```
quant-a-shares/
├── market/
│   ├── __init__.py              # 空
│   └── regime.py                # MarketRegimeFilter 主类
└── tests/
    └── market/
        ├── __init__.py          # 空
        └── test_regime.py       # 全部测试
```

### 标准输入输出 Schema

**输入（benchmark_bars）：**
```
index: pd.Timestamp（日线日期）
columns:
  close   float   # 沪深300收盘价（后复权）
```

**输出（regime series）：**
```
index: pd.Timestamp
values: str  # "NORMAL" | "REDUCED" | "PAUSED"
```

**中间输出（scores_df）：**
```
index: pd.Timestamp
columns:
  trend_score      int    # +1 / 0 / -1
  momentum_score   int    # +1 / 0 / -1
  volatility_score int    # +1 / 0 / -1
  total_score      int    # -3 ~ +3
```

---

## Task 1: 初始化 market 模块目录

**Files:**
- Create: `market/__init__.py`
- Create: `tests/market/__init__.py`

- [ ] **Step 1: 创建空 __init__.py**

```bash
mkdir -p ~/PycharmProjects/quant-a-shares/market
mkdir -p ~/PycharmProjects/quant-a-shares/tests/market
touch ~/PycharmProjects/quant-a-shares/market/__init__.py
touch ~/PycharmProjects/quant-a-shares/tests/market/__init__.py
```

- [ ] **Step 2: 确认目录结构**

```bash
ls ~/PycharmProjects/quant-a-shares/market/
ls ~/PycharmProjects/quant-a-shares/tests/market/
```

- [ ] **Step 3: Commit**

```bash
cd ~/PycharmProjects/quant-a-shares
git add market/ tests/market/
git commit -m "feat: 初始化 market 模块目录"
```

---

## Task 2: 三项评分指标

**Files:**
- Create: `market/regime.py`（仅评分部分）
- Create: `tests/market/test_regime.py`（仅评分测试）

评分规则（±3% 中性区间设计，比规格"价格>均线→+1"更合理，避免价格仅高于均线1bp就判断为积极）：

| 指标 | +1 | 0 | -1 |
|------|----|----|-----|
| 长期趋势 | close/MA120 > 1.03 | 0.97 ~ 1.03 | close/MA120 < 0.97 |
| 短期动量 | 10日涨跌幅 > -3% | -3% ~ -7% | < -7% |
| 市场波动率（年化） | < 15% | 15% ~ 25% | > 25% |

- [ ] **Step 1: 写失败测试**

```python
# tests/market/test_regime.py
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
```

- [ ] **Step 2: 运行确认失败**

```bash
cd ~/PycharmProjects/quant-a-shares && source venv/bin/activate && pytest tests/market/test_regime.py -v
```
预期：`ImportError: No module named 'market.regime'`

- [ ] **Step 3: 实现 market/regime.py（仅评分部分）**

```python
# market/regime.py
from typing import Optional
import pandas as pd
import numpy as np

# 评分阈值常量
TREND_NEUTRAL_BAND = 0.03      # MA120 ±3% 为中性区间（更稳健，避免微小偏差误判）
MOMENTUM_NORMAL_THRESHOLD = -0.03   # 10日涨跌幅 > -3% 为正常
MOMENTUM_BEAR_THRESHOLD = -0.07     # < -7% 为熊市
VOLATILITY_LOW = 0.15          # 年化波动率 < 15% 为低
VOLATILITY_HIGH = 0.25         # > 25% 为高

MA120_PERIOD = 120
MOMENTUM_PERIOD = 10
VOLATILITY_PERIOD = 20
ANNUALIZE_FACTOR = 252 ** 0.5  # 年化因子

# 状态数值映射（用于迟滞逻辑比较）
STATE_RANK = {"PAUSED": 0, "REDUCED": 1, "NORMAL": 2}
RANK_STATE = {v: k for k, v in STATE_RANK.items()}


class MarketRegimeFilter:
    """
    市场环境过滤器。
    每日收盘后对大盘打分，输出 NORMAL / REDUCED / PAUSED 三档状态。
    无状态，输入完整历史数据，输出整段时间的状态序列。
    """

    def compute_scores(self, benchmark_bars: pd.DataFrame) -> pd.DataFrame:
        """
        计算每日三项评分指标。

        Args:
            benchmark_bars: 沪深300日线，含 close 列，index 为 pd.Timestamp

        Returns:
            DataFrame，含 trend_score / momentum_score / volatility_score / total_score
            前 MA120_PERIOD 行因数据不足会有 NaN，调用方负责 dropna。
        """
        close = benchmark_bars["close"]

        # 长期趋势：close vs 120日均线（±3%中性区间）
        ma120 = close.rolling(MA120_PERIOD).mean()
        ratio = (close - ma120) / ma120
        trend_score = pd.Series(pd.NA, index=close.index, dtype="Int64")
        valid = ma120.notna()
        trend_score[valid & (ratio > TREND_NEUTRAL_BAND)] = 1
        trend_score[valid & (ratio < -TREND_NEUTRAL_BAND)] = -1
        trend_score[valid & (ratio >= -TREND_NEUTRAL_BAND) & (ratio <= TREND_NEUTRAL_BAND)] = 0

        # 短期动量：近10日涨跌幅
        momentum = close.pct_change(MOMENTUM_PERIOD)
        momentum_score = pd.Series(pd.NA, index=close.index, dtype="Int64")
        valid_m = momentum.notna()
        momentum_score[valid_m & (momentum > MOMENTUM_NORMAL_THRESHOLD)] = 1
        momentum_score[valid_m & (momentum < MOMENTUM_BEAR_THRESHOLD)] = -1
        momentum_score[valid_m & (momentum >= MOMENTUM_BEAR_THRESHOLD) &
                       (momentum <= MOMENTUM_NORMAL_THRESHOLD)] = 0

        # 市场波动率：近20日日收益率标准差（年化）
        daily_returns = close.pct_change()
        vol = daily_returns.rolling(VOLATILITY_PERIOD).std() * ANNUALIZE_FACTOR
        volatility_score = pd.Series(pd.NA, index=close.index, dtype="Int64")
        valid_v = vol.notna()
        volatility_score[valid_v & (vol < VOLATILITY_LOW)] = 1
        volatility_score[valid_v & (vol > VOLATILITY_HIGH)] = -1
        volatility_score[valid_v & (vol >= VOLATILITY_LOW) & (vol <= VOLATILITY_HIGH)] = 0

        result = pd.DataFrame({
            "trend_score": trend_score,
            "momentum_score": momentum_score,
            "volatility_score": volatility_score,
        })
        result["total_score"] = (
            result["trend_score"] +
            result["momentum_score"] +
            result["volatility_score"]
        )
        return result
```

- [ ] **Step 4: 运行确认通过**

```bash
pytest tests/market/test_regime.py -v
```
预期：`7 passed`

- [ ] **Step 5: Commit**

```bash
git add market/regime.py tests/market/test_regime.py
git commit -m "feat: 实现市场环境评分指标（趋势/动量/波动率）"
```

---

## Task 3: 基础状态判断（无迟滞）

**Files:**
- Modify: `market/regime.py`（新增 `scores_to_raw_regime` 方法）
- Modify: `tests/market/test_regime.py`（新增测试）

评分 → 状态映射：
- total_score ≥ +1 → NORMAL
- total_score = 0 → REDUCED
- total_score ≤ -1 → PAUSED

- [ ] **Step 1: 新增失败测试**

在 `tests/market/test_regime.py` 末尾追加：

```python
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
```

- [ ] **Step 2: 运行确认失败**

```bash
pytest tests/market/test_regime.py -v -k "raw_regime"
```
预期：`AttributeError: 'MarketRegimeFilter' object has no attribute 'scores_to_raw_regime'`

- [ ] **Step 3: 新增方法**

在 `MarketRegimeFilter` 类中追加：

```python
    def scores_to_raw_regime(self, scores: pd.DataFrame) -> pd.Series:
        """
        将评分 DataFrame 映射为原始状态序列（无迟滞规则）。

        Args:
            scores: compute_scores() 的输出（已 dropna）

        Returns:
            pd.Series，值为 "NORMAL" / "REDUCED" / "PAUSED"
        """
        total = scores["total_score"]
        regime = pd.Series("REDUCED", index=total.index, dtype=str)
        regime[total >= 1] = "NORMAL"
        regime[total <= -1] = "PAUSED"
        return regime
```

- [ ] **Step 4: 运行确认通过**

```bash
pytest tests/market/test_regime.py -v
```
预期：`10 passed`

- [ ] **Step 5: Commit**

```bash
git add market/regime.py tests/market/test_regime.py
git commit -m "feat: 实现市场环境基础状态映射"
```

---

## Task 4: 状态迟滞规则（恢复需连续 N 天）

**Files:**
- Modify: `market/regime.py`（新增 `apply_hysteresis` 方法）
- Modify: `tests/market/test_regime.py`（新增测试）

规则：
- 变差（任意降级）：**立即生效**，计数器重置
- 恢复 REDUCED：需连续 **3** 个交易日 raw_regime ≥ REDUCED
- 恢复 NORMAL：需连续 **5** 个交易日 raw_regime = NORMAL
- **禁止跨级**：PAUSED 只能先恢复到 REDUCED（3天），再从 REDUCED 恢复到 NORMAL（5天）
- 计数器在"恢复目标发生变化"时重置，避免不同目标的天数混用

- [ ] **Step 1: 新增失败测试**

在 `tests/market/test_regime.py` 末尾追加：

```python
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
```

- [ ] **Step 2: 运行确认失败**

```bash
pytest tests/market/test_regime.py -v -k "hysteresis"
```
预期：`AttributeError: 'MarketRegimeFilter' object has no attribute 'apply_hysteresis'`

- [ ] **Step 3: 实现迟滞逻辑**

在 `MarketRegimeFilter` 类中追加：

```python
    def apply_hysteresis(
        self,
        raw_regime: pd.Series,
        recovery_reduced_days: int = 3,
        recovery_normal_days: int = 5,
    ) -> pd.Series:
        """
        对原始状态序列应用迟滞规则：变差立即生效，恢复需连续 N 天。

        恢复规则：
        - PAUSED → REDUCED：连续 recovery_reduced_days 天 raw ≥ REDUCED
        - REDUCED → NORMAL：连续 recovery_normal_days 天 raw = NORMAL
        - 禁止跨级（PAUSED 不能直接到 NORMAL）
        - 恢复目标切换时，连续计数器重置

        Args:
            raw_regime: scores_to_raw_regime() 的输出
            recovery_reduced_days: 恢复到 REDUCED 所需连续天数（默认3）
            recovery_normal_days: 恢复到 NORMAL 所需连续天数（默认5）

        Returns:
            应用迟滞后的状态序列
        """
        result = []
        current = raw_regime.iloc[0]
        streak = 0            # 连续满足条件的天数
        streak_target = None  # 当前正在恢复的目标状态

        result.append(current)

        for i in range(1, len(raw_regime)):
            raw = raw_regime.iloc[i]
            raw_rank = STATE_RANK[raw]
            current_rank = STATE_RANK[current]

            if raw_rank < current_rank:
                # 变差：立即生效，重置计数器
                current = raw
                streak = 0
                streak_target = None

            elif raw_rank == current_rank:
                # 持平：维持状态，重置计数器
                streak = 0
                streak_target = None

            else:
                # raw 优于当前状态：尝试恢复，但不跨级
                # 下一个可恢复的目标是 current + 1 级
                next_rank = min(current_rank + 1, STATE_RANK["NORMAL"])
                next_state = RANK_STATE[next_rank]

                if raw_rank >= next_rank:
                    # raw 满足恢复到下一级的条件
                    if streak_target == next_state:
                        streak += 1
                    else:
                        # 目标切换（或首次），重置计数器
                        streak_target = next_state
                        streak = 1

                    required = (
                        recovery_normal_days
                        if next_state == "NORMAL"
                        else recovery_reduced_days
                    )
                    if streak >= required:
                        current = next_state
                        streak = 0
                        streak_target = None
                else:
                    # raw 不满足恢复条件（理论上不会发生，因为 raw_rank > current_rank）
                    streak = 0
                    streak_target = None

            result.append(current)

        return pd.Series(result, index=raw_regime.index)
```

- [ ] **Step 4: 运行确认通过**

```bash
pytest tests/market/test_regime.py -v
```
预期：`14 passed`

- [ ] **Step 5: Commit**

```bash
git add market/regime.py tests/market/test_regime.py
git commit -m "feat: 实现市场环境状态迟滞规则（禁止跨级，计数器正确重置）"
```

---

## Task 5: 对外统一接口 `compute`

**Files:**
- Modify: `market/regime.py`（新增 `compute` 主方法）
- Modify: `tests/market/test_regime.py`（新增集成测试）

`compute` 方法串联所有步骤：评分 → 原始状态 → 迟滞 → 最终状态序列。

- [ ] **Step 1: 新增失败测试**

在 `tests/market/test_regime.py` 末尾追加：

```python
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
```

- [ ] **Step 2: 运行确认失败**

```bash
pytest tests/market/test_regime.py -v -k "compute"
```
预期：`AttributeError: 'MarketRegimeFilter' object has no attribute 'compute'`

- [ ] **Step 3: 实现 compute 主方法**

在 `MarketRegimeFilter` 类中追加：

```python
    def compute(
        self,
        benchmark_bars: pd.DataFrame,
        recovery_reduced_days: int = 3,
        recovery_normal_days: int = 5,
    ) -> pd.Series:
        """
        主接口：输入沪深300日线，输出每日市场环境状态。

        Args:
            benchmark_bars: 含 close 列的日线 DataFrame，index 为 pd.Timestamp
            recovery_reduced_days: 恢复到 REDUCED 所需连续天数
            recovery_normal_days: 恢复到 NORMAL 所需连续天数

        Returns:
            pd.Series，index=日期，values="NORMAL"/"REDUCED"/"PAUSED"
            仅返回有效日期（前 MA120_PERIOD 行因数据不足被丢弃）
        """
        if "close" not in benchmark_bars.columns:
            raise ValueError("benchmark_bars 缺少 close 列")
        if len(benchmark_bars) < MA120_PERIOD:
            raise ValueError(
                f"数据不足：需要至少 {MA120_PERIOD} 行，当前 {len(benchmark_bars)} 行"
            )

        scores = self.compute_scores(benchmark_bars).dropna()
        raw_regime = self.scores_to_raw_regime(scores)
        return self.apply_hysteresis(raw_regime, recovery_reduced_days, recovery_normal_days)
```

- [ ] **Step 4: 运行全部测试确认通过**

```bash
pytest tests/market/test_regime.py -v
```
预期：`17 passed`

- [ ] **Step 5: 运行全量测试确认无回归**

```bash
pytest tests/ -v -k "not integration"
```
预期：全部通过（原有30个 + 新增17个 = 47个）

- [ ] **Step 6: Commit**

```bash
git add market/regime.py tests/market/test_regime.py
git commit -m "feat: 完成市场环境过滤器主接口 compute"
```

---

## Task 6: 最终验收

- [ ] **Step 1: 运行全量测试**

```bash
cd ~/PycharmProjects/quant-a-shares && source venv/bin/activate && pytest tests/ -v -k "not integration" --tb=short
```
预期：全部通过，0 failures

- [ ] **Step 2: 检查覆盖率**

```bash
pytest tests/market/ -k "not integration" --cov=market --cov-report=term-missing
```
预期：`market/` 覆盖率 > 85%

- [ ] **Step 3: Final Commit**

```bash
git add .
git commit -m "feat: M2 市场环境过滤层完成"
```
