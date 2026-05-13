# V2 专业化升级设计文档

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将量化验证室从散户级回测工具升级为专业级量化策略验证平台，支持双轨内容输出（小红书+公众号）和多因子分析。

**Architecture:** Pipeline DAG架构，将现有线性publish.py拆分为独立Stage，通过统一的StrategyResult数据结构传递。新增专业分析层（analytics/）、因子分离（signals/factors/）、双轨内容渲染（content/）、多因子组合器（combiner/）。

**Tech Stack:** Python 3.9, pandas, numpy, matplotlib（公众号图表）, Chart.js（小红书卡片）, Playwright（截图）, Jinja2（模板）

---

## 1. 设计背景

### 1.1 当前状态（v1.0）

- 9个单因子策略已回测（ep01-ep09）
- 社媒卡片系统（5卡模板 + Chart.js扫盲图 + Playwright截图）
- 一键发布流程（publish.py线性串联所有步骤）
- 验证体系：Walk-Forward + Permutation Test
- 指标：胜率、年化收益、最大回撤、Sharpe（已计算但未展示在卡片/帖子中）
- 单渠道输出：小红书

### 1.2 升级目标

1. **专业指标体系** — Sharpe/Sortino/Calmar/IC/ICIR等，参考QuantStats和学术标准
2. **双轨内容** — 小红书精简版 + 公众号准论文级Markdown长文
3. **Pipeline架构** — 分步可控的DAG编排，替代线性publish.py
4. **因子分离** — 连续因子值 + 二值信号两层，支持IC检验和多因子组合
5. **多因子系统** — IC检验 + 因子相关性 + 投票制/打分组合

### 1.3 设计约束

- **不做ML组合** — 定位是"固定规则验证"，引入ML不符合社媒诚信原则
- **不调参** — 目标是验证"网上流传的参数"，不做参数优化
- **不破坏v1功能** — 迁移期间 `python run/publish.py --strategy kdj` 保持可用
- **自研指标** — 不依赖QuantStats库，自己实现，参考专业公式，Chart.js风格统一

---

## 2. 整体架构

### 2.1 目录结构

```
quant-a-shares/
├── data/                    # 数据层（不变）
│   └── cache/               # BaoStock pickle缓存
│
├── signals/                 # 信号层（改造）
│   ├── factors/             # ★ 新增：因子计算层（连续值）
│   │   ├── base.py          # FactorBase抽象基类
│   │   ├── kdj.py           # 输出 kdj_k, kdj_d, kdj_j 连续值
│   │   ├── macd.py          # 输出 dif, dea, histogram
│   │   ├── ma_cross.py      # 输出 ma5, ma20, ma5_ma20_ratio
│   │   ├── rsi.py           # 输出 rsi_14（预留）
│   │   ├── breakout.py      # 输出 high_20d_ratio, volume_ratio
│   │   ├── oversold.py      # 输出 consecutive_drop_count, drop_magnitude
│   │   └── pullback.py      # 输出 pullback_pct, volume_ratio
│   ├── generator.py         # ★ 新增：SignalGenerator（Factor + 阈值 → SignalResult）
│   ├── registry.py          # ★ 新增：因子+阈值注册表
│   ├── common_filter.py     # 保留
│   ├── eod_signal.py        # 保留（内部重构为调用factors/）
│   ├── kdj_signal.py        # 保留（内部重构为调用factors/）
│   └── ...                  # 其他信号类同理
│
├── backtest/                # 回测引擎层（小改）
│   ├── engine.py            # 不变
│   ├── portfolio.py         # 不变
│   ├── exit_tracker.py      # 不变
│   └── metrics.py           # 保留基础指标计算
│
├── analytics/               # ★ 新增：专业分析层
│   ├── metrics.py           # 专业指标：Sharpe/Sortino/Calmar/MDD Duration/Profit Factor/Expectancy/Tail Ratio
│   ├── rolling.py           # Walk-Forward（从backtest/rolling_backtest.py迁移+增强）
│   ├── permutation.py       # Permutation Test（从backtest/permutation_test.py迁移）
│   ├── path_analysis.py     # 路径分析（从backtest/path_analysis.py迁移，auto_findings移到content/shared/）
│   ├── monte_carlo.py       # ★ 新增：Monte Carlo路径模拟
│   ├── robustness.py        # ★ 新增：参数稳健性检验
│   └── tearsheet.py         # ★ 新增：报告数据汇总（为content层提供结构化数据）
│
├── combiner/                # ★ 新增：多因子组合层
│   ├── factor_test.py       # IC/ICIR/IC衰减/分组回测
│   ├── correlation.py       # 因子间相关矩阵
│   ├── composer.py          # 投票制/等权打分组合器
│   └── report.py            # 多因子分析报告数据
│
├── content/                 # ★ 新增：内容渲染层（双轨）
│   ├── xiaohongshu/         # 小红书渲染器
│   │   ├── cards.py         # 从backtest/social_cards.py迁移
│   │   ├── post.py          # 从run/generate_post.py迁移
│   │   ├── scorer.py        # 从run/post_scorer.py迁移（NoteRx评分）
│   │   └── templates/       # 从backtest/templates/迁移
│   ├── wechat/              # 公众号渲染器
│   │   ├── article.py       # Markdown长文生成
│   │   ├── charts.py        # matplotlib专业图表生成
│   │   └── templates/       # Markdown文章模板
│   └── shared/              # 共享内容逻辑
│       ├── findings.py      # auto_findings（从path_analysis迁移）
│       └── formatter.py     # 数字/百分比格式化工具
│
├── pipeline/                # ★ 新增：编排层
│   ├── stages.py            # Stage基类 + 所有Stage定义
│   ├── runner.py            # DAG编排器（串联/单步两种模式）
│   ├── cache.py             # Stage缓存失效（SHA256指纹：策略配置+git SHA）
│   └── result.py            # StrategyResult统一数据结构
│
├── run/                     # CLI入口层（瘦身）
│   ├── cli.py               # ★ 新增：统一CLI入口
│   ├── publish.py           # 重写为薄编排层
│   ├── strategy_registry.py # 保留，增加因子注册
│   └── screenshot_cards.py  # 保留
│
├── risk/                    # 风控层（不变）
├── tests/                   # 测试（跟随模块迁移）
├── output/                  # 输出目录（.gitignore）
└── docs/
    └── superpowers/specs/   # 设计文档
```

### 2.2 数据流（Pipeline DAG）

```
Stage 1: DataLoad
  输入: strategy_key, max_stocks(可选)
  输出: trading_days, daily_bars, universe_df, szzz_bars, regime_dict, bars_by_date

Stage 2: FactorCompute
  输入: daily_bars, universe_df
  输出: factor_values (pd.DataFrame, 全时段因子连续值)
  依赖: Stage 1

Stage 3: SignalGenerate
  输入: factor_values, 阈值规则
  输出: signal_fn (date → List[SignalResult])
  依赖: Stage 2

Stage 4: Backtest
  输入: signal_fn, trading_days, bars_by_date
  输出: results (dict[str, BacktestResult])，三段回测
  依赖: Stage 3

Stage 5: Analyze
  输入: results, factor_values, trading_days, bars_by_date
  输出: pro_metrics, rolling, permutation, monte_carlo, robustness, path_stats, findings
  依赖: Stage 4, Stage 2

Stage 6: RenderXiaohongshu
  输入: StrategyResult
  输出: cards.html, post.txt, score_report.txt, screenshots/
  依赖: Stage 5

Stage 7: ExportCoworkBrief（原 RenderWechat，分工调整后重命名）
  输入: StrategyResult
  输出: cowork_brief.md, charts/, stage_status.json（每 stage 状态）
  依赖: Stage 5
  说明: Code 不写公众号文章正文，只导出供 Cowork 写作的素材包：
    - cowork_brief.md：核心指标、findings、合规清单、目标读者、图表说明
    - charts/：matplotlib 生成的 8 张专业图表 PNG
    - 公众号 article.md 由 Cowork 读 brief 后撰写
```

Stage 6和Stage 7互相独立，可以单独执行。

---

## 3. 核心数据结构

### 3.1 StrategyResult（pipeline中枢）

```python
from dataclasses import dataclass, field
from typing import Optional
import pandas as pd
from backtest import BacktestResult
from run.strategy_registry import StrategyConfig

@dataclass
class MonteCarloResult:
    """Monte Carlo模拟结果。"""
    n_simulations: int              # 模拟次数（默认1000）
    terminal_values: list[float]    # 终值分布
    var_5: float                    # 5%分位终值
    var_95: float                   # 95%分位终值
    median: float                   # 中位数终值
    prob_positive: float            # 正收益概率

@dataclass
class RobustnessResult:
    """参数稳健性检验结果。"""
    param_name: str                 # 参数名称
    param_values: list[float]       # 参数取值网格（核心参数±20%）
    sharpe_values: list[float]      # 对应Sharpe值
    annual_return_values: list[float]  # 对应年化收益
    is_robust: bool                 # Sharpe变化<30%则稳健

@dataclass
class RollingSummary:
    """Walk-Forward滚动验证汇总。"""
    windows: list                   # WindowResult列表
    pass_rate: float                # 通过率
    avg_sharpe: float               # 窗口平均Sharpe
    sharpe_std: float               # Sharpe标准差

@dataclass
class StrategyResult:
    """单策略完整分析结果。"""
    # 元信息
    strategy_key: str
    strategy_config: StrategyConfig

    # 回测结果（三段）
    results: dict[str, BacktestResult]  # {"bear": ..., "range": ..., "bull": ...}

    # 因子数据
    factor_values: pd.DataFrame         # 全时段因子连续值

    # 专业指标
    pro_metrics: dict[str, dict] = field(default_factory=dict)   # {"bear": {...}, "range": {...}, "bull": {...}}
    overall_metrics: dict = field(default_factory=dict)           # 三年合并指标

    # 验证结果
    rolling: Optional[RollingSummary] = None
    permutation: Optional[dict] = None
    monte_carlo: Optional[MonteCarloResult] = None
    robustness: list[RobustnessResult] = field(default_factory=list)

    # 路径分析
    path_stats: list = field(default_factory=list)

    # 自动发现
    findings: list[dict] = field(default_factory=list)
```

### 3.2 Stage间数据持久化

每个Stage运行后序列化到 `output/ep{NN}-{key}/stage_data/`。

**缓存失效机制：** 每个Stage输出附带一个 `.meta.json` 文件，记录生成时的指纹：

```python
# pipeline/cache.py
import hashlib, json

def compute_cache_key(strategy_config: dict, stage_name: str) -> str:
    """基于策略配置+代码版本生成缓存指纹。
    
    指纹由以下内容的SHA256组成：
    1. strategy_config 的JSON序列化（排序key）
    2. 当前git HEAD SHA（代码版本）
    3. stage_name
    
    任何参数变更或代码变更都会使缓存失效。
    """
    config_str = json.dumps(strategy_config, sort_keys=True, default=str)
    git_sha = _get_git_sha()  # subprocess: git rev-parse HEAD
    raw = f"{config_str}|{git_sha}|{stage_name}"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]

def is_cache_valid(stage_data_dir: str, stage_name: str, strategy_config: dict) -> bool:
    """检查缓存是否有效。读取.meta.json中的key与当前计算的key比较。"""
    meta_path = f"{stage_data_dir}/{stage_name}.meta.json"
    if not os.path.exists(meta_path):
        return False
    with open(meta_path) as f:
        meta = json.load(f)
    return meta["cache_key"] == compute_cache_key(strategy_config, stage_name)
```

```
output/ep09-kdj/
├── stage_data/
│   ├── factors.parquet        # Stage 2 输出
│   ├── factors.meta.json      # 缓存指纹 {"cache_key": "a1b2c3...", "created_at": "..."}
│   ├── backtest.pkl           # Stage 4 输出
│   ├── backtest.meta.json
│   ├── analysis.json          # Stage 5 输出（指标数值）
│   ├── analysis.meta.json
│   └── strategy_result.pkl    # 完整StrategyResult快照
├── xiaohongshu/
│   ├── cards.html
│   ├── post.txt
│   ├── score_report.txt
│   └── screenshots/
└── wechat/
    ├── article.md
    └── charts/                # matplotlib PNG图表
```

---

## 4. 专业指标体系

### 4.1 核心指标（analytics/metrics.py）

所有公式参考 QuantStats 和 Marcos López de Prado 学术标准。

| 指标 | 函数签名 | 公式 |
|------|---------|------|
| Sharpe Ratio | `sharpe_ratio(returns, rf=0.02)` | (Rp - Rf) / σp × √252 |
| Sortino Ratio | `sortino_ratio(returns, rf=0.02)` | (Rp - Rf) / σ_downside × √252 |
| Calmar Ratio | `calmar_ratio(annual_return, max_dd)` | annual_return / max_drawdown |
| Max Drawdown | `max_drawdown(nav_series)` | max((peak - trough) / peak) |
| Max DD Duration | `max_dd_duration(nav_series)` | 最大回撤恢复天数（交易日） |
| Profit Factor | `profit_factor(trades)` | Σ盈利 / Σ亏损（绝对值） |
| Win/Loss Ratio | `win_loss_ratio(trades)` | avg_win / avg_loss |
| Expectancy | `expectancy(trades)` | win_rate × avg_win - loss_rate × avg_loss |
| Tail Ratio | `tail_ratio(returns)` | abs(95th percentile / 5th percentile) |
| Deflated Sharpe | `deflated_sharpe(sharpe, n_trials, ...)` | Bailey & López de Prado (2014) |

**输入规范：**
- `returns`: `pd.Series`，日收益率序列（nav.pct_change().dropna()）
- `trades`: `list[TradeRecord]`
- `nav_series`: `pd.Series`，归一化净值序列

**Sortino Ratio 实现细节：**
```python
def sortino_ratio(returns: pd.Series, rf: float = 0.02) -> float:
    """只惩罚下行波动。
    
    注意：分母使用全部交易日的下行偏差（正收益日记为0），
    而非仅取负收益日的标准差。后者会因样本量减少而低估风险。
    """
    excess = returns - rf / 252
    downside = np.minimum(excess, 0)  # 正收益日记为0，不排除
    downside_std = np.sqrt((downside**2).mean()) * np.sqrt(252)
    if downside_std == 0:
        return 0.0
    annual_return = (1 + returns.mean()) ** 252 - 1
    return (annual_return - rf) / downside_std
```

**Deflated Sharpe Ratio 实现细节：**
```python
def deflated_sharpe(
    observed_sharpe: float,
    n_trials: int,        # 测试了多少个策略
    n_returns: int,       # 收益序列长度
    skewness: float,      # 收益偏度
    kurtosis: float,      # 收益峰度
) -> float:
    """校正多重检验偏差。López de Prado (2014)。
    
    Returns: p-value。p < 0.05 表示Sharpe显著非随机。
    """
    from scipy import stats
    # E[max(Sharpe)] under null hypothesis
    e_max_sharpe = stats.norm.ppf(1 - 1/n_trials) * np.sqrt(1/n_returns)
    # Adjust for non-normality
    sharpe_std = np.sqrt(
        (1 - skewness * observed_sharpe + (kurtosis - 1) / 4 * observed_sharpe**2)
        / n_returns
    )
    test_stat = (observed_sharpe - e_max_sharpe) / sharpe_std
    return 1 - stats.norm.cdf(test_stat)
```

### 4.2 Monte Carlo模拟（analytics/monte_carlo.py）

```python
def simulate(
    daily_returns: pd.Series,
    n_simulations: int = 1000,
    n_days: int = 252,
    seed: int = 42,
) -> MonteCarloResult:
    """基于历史日收益分布的Bootstrap Monte Carlo模拟。
    
    方法：从历史日收益中有放回抽样，构建N条模拟路径。
    输出：终值分布、VaR、正收益概率。
    """
```

### 4.3 稳健性检验（analytics/robustness.py）

```python
def robustness_check(
    strategy_key: str,
    param_name: str,           # 如 "K_OVERSOLD" (KDJ), "FAST_PERIOD" (MACD)
    param_range: list[float],  # 如 [10, 15, 20, 25, 30]（核心参数±20%）
    run_backtest_fn: callable, # 接受参数值、返回BacktestResult的函数
) -> RobustnessResult:
    """参数稳健性检验：核心参数±20%范围内的Sharpe稳定性。
    
    判定稳健：param_range内Sharpe最大变化<30%。
    输出：各参数值对应的Sharpe和年化收益，以及稳健性判定。
    """
```

### 4.4 验证指标汇总

| 方法 | 模块 | 状态 |
|------|------|------|
| Walk-Forward | analytics/rolling.py | 迁移自backtest/ |
| Permutation Test | analytics/permutation.py | 迁移自backtest/ |
| Deflated Sharpe Ratio | analytics/metrics.py | 新增 |
| Monte Carlo VaR | analytics/monte_carlo.py | 新增 |
| 稳健性检验 | analytics/robustness.py | 新增 |

---

## 5. 因子分离

### 5.1 FactorBase抽象基类

```python
# signals/factors/base.py
from abc import ABC, abstractmethod
import pandas as pd

class FactorBase(ABC):
    """因子计算基类。
    
    每个因子类负责：
    1. 从daily_bars计算连续因子值
    2. 输出DataFrame，列名为因子名（如 kdj_k, kdj_d, kdj_j）
    3. 每行对应一个 (date, code) 组合
    """
    
    @property
    @abstractmethod
    def factor_names(self) -> list[str]:
        """因子列名列表。"""
        ...
    
    @abstractmethod
    def compute(self, daily_bars: pd.DataFrame) -> pd.DataFrame:
        """计算因子值。
        
        Args:
            daily_bars: 全量日线数据，含 date/code/open/high/low/close/volume/turn 等列
        
        Returns:
            DataFrame，MultiIndex(date, code)，列为 self.factor_names。
            所有下游消费者（IC检验、信号生成、组合器）均依赖此MultiIndex做截面操作。
        """
        ...
```

### 5.2 示例：KDJ因子

```python
# signals/factors/kdj.py
class KDJFactor(FactorBase):
    """KDJ指标因子。输出 kdj_k, kdj_d, kdj_j 三列连续值。"""
    
    N = 9
    M1 = 3
    M2 = 3
    
    @property
    def factor_names(self) -> list[str]:
        return ["kdj_k", "kdj_d", "kdj_j"]
    
    def compute(self, daily_bars: pd.DataFrame) -> pd.DataFrame:
        """从日线数据计算KDJ三值。
        
        逻辑从现有 kdj_signal.py 的 _compute_kdj() 和 run_strategy.py 的预计算代码提取。
        RSV = (Close - Low_N) / (High_N - Low_N) × 100
        K = 2/3 × K_prev + 1/3 × RSV
        D = 2/3 × D_prev + 1/3 × K
        J = 3K - 2D
        """
        ...
```

### 5.3 SignalGenerator

```python
# signals/generator.py
class SignalGenerator:
    """因子 + 阈值规则 → 二值信号。"""
    
    def __init__(self, factor: FactorBase, rules: dict):
        """
        Args:
            factor: 因子计算器
            rules: 阈值规则，如 {"kdj_k": {"op": "<", "value": 20}, "cross": {"k_above_d": True}}
        """
        self.factor = factor
        self.rules = rules
    
    def generate(self, factor_values: pd.DataFrame, date) -> list[SignalResult]:
        """对给定日期应用阈值规则，输出信号列表。"""
        ...
```

### 5.4 向后兼容

现有信号类（如 KDJSignal）保持对外接口不变，内部重构为：
1. 调用 `KDJFactor.compute()` 获取连续值
2. 应用阈值规则生成信号
3. `compute()` 方法签名和返回值不变

---

## 6. 多因子组合系统

### 6.1 因子质量检验（combiner/factor_test.py）

```python
def compute_ic(
    factor_values: pd.Series,       # 某因子某日的截面值
    forward_returns: pd.Series,     # 对应的未来N日收益
) -> float:
    """因子值与未来收益的Spearman Rank IC。"""

def compute_ic_series(
    factor_df: pd.DataFrame,        # 因子值，index=(date,code)
    returns_df: pd.DataFrame,       # 未来N日收益
    factor_name: str,
) -> pd.Series:
    """每日截面IC的时序。"""

def compute_icir(ic_series: pd.Series) -> float:
    """IC均值 / IC标准差。ICIR > 0.5 视为有效因子。"""

def ic_decay(
    factor_df: pd.DataFrame,
    daily_bars: pd.DataFrame,
    factor_name: str,
    max_days: int = 20,
) -> pd.Series:
    """IC随持仓天数1-20日的衰减曲线。"""

def quantile_returns(
    factor_df: pd.DataFrame,
    returns_df: pd.DataFrame,
    factor_name: str,
    n_quantiles: int = 5,
) -> pd.DataFrame:
    """按因子值分N组，计算各组累积收益。
    
    Returns:
        DataFrame，列为 Q1-Q5，行为日期，值为累积收益。
        Q1为因子值最低组，Q5为最高组。
        若因子有效，Q5-Q1应有显著差异。
    """
```

### 6.2 因子相关矩阵（combiner/correlation.py）

```python
def compute_factor_correlation(
    factor_dfs: dict[str, pd.DataFrame],  # {"kdj": df, "macd": df, ...}
    method: str = "spearman",
) -> pd.DataFrame:
    """计算因子间截面相关矩阵。
    
    对每个日期计算因子间截面相关，然后取时序均值。
    相关>0.7的因子对视为冗余。
    """
```

### 6.3 组合器（combiner/composer.py）

```python
def vote_combine(
    signals: dict[str, pd.DataFrame],  # {strategy_key: DataFrame(index=date, columns=codes, values=bool)}
    min_votes: int = 3,
) -> pd.DataFrame:
    """投票制组合：某stock在某date被≥K个因子同时选中才买入。
    
    Args:
        signals: 每个策略的信号矩阵，True表示该日该股有买入信号
        min_votes: 最少需要几个因子同时看多
    
    Returns:
        DataFrame(index=date, columns=codes, values=bool)，组合后的信号矩阵
    """

def score_combine(
    factor_values: dict[str, pd.DataFrame],  # 各因子连续值
    weights: dict[str, float],                # 因子权重（等权或IC加权）
    top_n: int = 20,
) -> dict[str, list[str]]:
    """打分制组合：加权打分后取top N。
    
    每日对全市场股票计算加权综合得分，买入得分最高的N只。
    """
```

### 6.4 多因子报告（combiner/report.py）

```python
def factor_comparison_table(
    results: dict[str, StrategyResult],
) -> pd.DataFrame:
    """所有因子横向对比表。
    
    列：因子名、IC、ICIR、Sharpe、MDD、胜率、年化、Profit Factor
    """

def combination_vs_single(
    combined_result: BacktestResult,
    single_results: dict[str, BacktestResult],
) -> dict:
    """组合策略 vs 最优单因子 vs 沪深300基准对比。"""
```

---

## 7. 内容渲染层

### 7.1 小红书渲染器（content/xiaohongshu/）

从现有代码迁移，核心变化：
- 数据卡增加Sharpe/MDD展示
- post.txt文案中用专业指标替代单纯胜率+年化
- NoteRx评分保留在此

**数据卡升级（data_card.html模板改动）：**
```
现在：                        升级后：
❌ 2022 熊市：222笔          ❌ 2022 熊市：222笔
   胜率35%，年化-34.4%          胜率35%，年化-34.4%
                                 Sharpe -1.2 | 最大回撤 42%
```

**post.txt文案升级：**
```
现在：887笔交易，只有牛市勉强回正。

升级后：887笔交易，Sharpe -0.8，最大回撤42%，
       Profit Factor仅0.6（每亏1元只赚回0.6元）。
       Deflated Sharpe p=0.73，无法排除随机因素。
```

### 7.2 公众号渲染器（content/wechat/）

> **分工说明（双 Agent 协作，2026-05-09 增补）：**
> - **Claude Code（本 Stage 7）：** 生成 `cowork_brief.md` + `charts/`，**不写文章正文**
> - **Claude Cowork（云端）：** 读 `cowork_brief.md` 后撰写 `output/ep{NN}-{key}/wechat/article.md`
> - 详见项目根 `CLAUDE.md` 协作约定

#### 7.2.0 cowork_brief.md 字段清单（Stage 7 核心输出）

Cowork 拿到这一个文件就能开始写作，不需要再翻其他 stage_data 文件（虽然有完整 bash 环境可深入）。

```yaml
strategy:
  ep: 11
  key: rsi
  name: "RSI 超卖反弹"
  issue_num: 11

generated_at: 2026-05-09T15:30:00+08:00

# 三段回测专业指标（已格式化为可读字符串）
metrics:
  bear_2022:
    trades: 222
    win_rate: "34.7%"
    annual: "-34.4%"
    sharpe: -1.2
    sortino: -0.9
    calmar: -0.81
    max_dd: "42%"
    profit_factor: 0.6
  range_2023: {...}
  bull_2024: {...}
  overall: {...}

# 因子质量
factor_quality:
  ic_mean: 0.012
  icir: 0.34
  ic_decay_summary: "1日IC=0.012，5日衰减至0.003"
  quantile_spread: "Q5-Q1 累积收益差 -2.3%"

# 验证结果
validation:
  walk_forward_pass_rate: "6/34 (18%)"
  permutation_percentile: "23%"
  monte_carlo_var5: "-45.2%"
  deflated_sharpe_pvalue: 0.73
  robustness:
    - param: "RSI_PERIOD"
      range: [10, 12, 14, 16, 18]
      sharpe_change: "<30% (稳健)"

# 自动发现的 findings（从 path_analysis 输出）
findings:
  - "胜率 34.7% 但盈亏比 1:0.6，每亏 1 元只赚回 0.6 元"
  - "Walk-Forward 通过率仅 18%，多数窗口无法泛化"
  - "Deflated Sharpe p=0.73，无法排除随机因素"

# 图表清单（每张图都有"该怎么解读"一句话）
charts:
  - path: "charts/ic_series.png"
    section: "3.1 IC 分析"
    description: "IC 时序图，含 60 日滚动均值；IC 均值低于 0.02 说明因子区分能力弱"
  - path: "charts/quantile_returns.png"
    section: "3.3 分组回测"
    description: "5 分位组累积收益曲线，Q5-Q1 差异不显著说明因子无单调性"
  # ... 其他 6 张

# 写作上下文（让 Cowork 校准语气）
# 默认值来自 docs/wechat-content-strategy.md，迭代以策略文件为准
writing_context:
  target_reader: "A 进阶散户（核心粘性）+ C 小白（流量基数）"
  tone_persona: "B+D 散户同路人 + 较真研究员"
  structure: "渐进深度 4 段：入门区(B调,~600) → 过渡区(~600) → 专业区(D调,~800) → 收束区(B调,~500)"
  word_count_cap: 3000  # 单期深度版/阶段总结封顶；超过必有水分
  word_count_target: "2500-3000（写完再压，字数是结果不是目标）"
  reverse_positioning: |
    这个号不告诉你买什么。
    教你怎么自己判断买不买。
    数据公开，方法公开，结论你自己得出。
    卖工具卖知识可以，替你按按钮永远不行。
  series_position: "Phase 1 第 11 期/共 11 期，下接总结帖"
  next_episode_hook: "Phase 2 多因子组合，候选：MACD+RSI 共振"
  pace_promise: "每周 1 篇深度，雷打不动"
  reverse_traffic: "文末加一句：'5 张钩子卡片+视觉版同步在同名小红书'"

# 评论区可引用语料（来自 KNOWLEDGE.md 摘录）
audience_quotes:
  - "线是主力画出来的"
  - "指标有延迟性，只能做提醒"

# 合规检查清单（Cowork 写完自查）
compliance_checklist:
  - "标题/摘要不暴露具体数字"
  - "不使用'胜率'，改用'历史上涨比例'（小红书；公众号可用专业术语）"
  - "不发表操作建议"
  - "结尾有免责声明"
```

#### 7.2.1 文章结构模板（article.py）

```markdown
# {策略名}：{N}年全A股实证研究

> 量化验证室 · 第{N}期 · {日期}

## 摘要
{3-4句：策略定义、数据范围、核心结论、IC检验结果}

## 1. 策略定义
### 1.1 指标原理
{指标数学定义，含公式}
### 1.2 交易规则
{买入条件、卖出条件、持仓期}
### 1.3 参数选择
{为什么用默认参数，不调参的理由}

## 2. 数据与方法论
### 2.1 数据来源
{BaoStock全量A股、时间范围、股票池过滤规则}
### 2.2 成本模型
{佣金万五/印花税动态/滑点0.1%}
### 2.3 偏差处理
{幸存者偏差处理：含退市股}
### 2.4 验证框架
{Walk-Forward / Permutation / Monte Carlo / 稳健性检验}

## 3. 因子质量检验
### 3.1 IC分析
{因子值与未来N日收益的Spearman相关}
{插入：IC时序图}
### 3.2 ICIR
{IC稳定性评估}
### 3.3 分组回测
{插入：5分位组累积收益曲线}

## 4. 回测结果
### 4.1 三段市场验证
{完整指标表格}

| 指标 | 2022熊市 | 2023震荡 | 2024牛市 |
|------|---------|---------|---------|
| 交易笔数 | | | |
| 胜率 | | | |
| 年化收益 | | | |
| Sharpe Ratio | | | |
| Sortino Ratio | | | |
| Calmar Ratio | | | |
| 最大回撤 | | | |
| 盈亏比 | | | |
| Profit Factor | | | |
| Expectancy | | | |

### 4.2 NAV曲线
{插入：策略 vs 沪深300}
### 4.3 月度收益热力图
{插入：12×3月度收益色块}
### 4.4 回撤分析
{插入：Top5回撤瀑布图}

## 5. 稳健性检验
### 5.1 Walk-Forward
{通过率、各窗口Sharpe分布}
### 5.2 随机化检验
{Permutation 1000次结果}
### 5.3 Monte Carlo模拟
{插入：1000条路径分布直方图}
### 5.4 参数稳健性检验
{插入：核心参数±20% Sharpe变化曲线}
### 5.5 Deflated Sharpe Ratio
{多重检验校正结果}

## 6. 结论
{策略有效性判断、局限性、对散户的建议}

## 附录
- 代码仓库：https://github.com/YIMINGJUSTICE/quant-a-shares
- 免责声明：以上是历史数据记录，不是操作建议，投资有风险自己判断

---
量化验证室 | 用数据验证每一个投资常识
```

#### 7.2.2 图表清单（charts.py）

使用 matplotlib 生成静态PNG，统一风格（深色主题，与卡片风格呼应）。

| 图表 | 函数 | 输入 | 章节 |
|------|------|------|------|
| IC时序图 | `plot_ic_series()` | IC Series + 滚动均值 | 3.1 |
| 分组收益曲线 | `plot_quantile_returns()` | 5组累积收益DataFrame | 3.3 |
| NAV对比曲线 | `plot_nav_comparison()` | 策略NAV + 基准NAV + 回撤阴影 | 4.2 |
| 月度热力图 | `plot_monthly_heatmap()` | 月度收益矩阵 | 4.3 |
| 回撤瀑布图 | `plot_drawdown_waterfall()` | Top5回撤(起止日期+深度+恢复天数) | 4.4 |
| MC分布直方图 | `plot_mc_distribution()` | 1000终值 + VaR标记 | 5.3 |
| 稳健性检验图 | `plot_robustness()` | 参数值 vs Sharpe曲线 | 5.4 |
| 因子相关热力图 | `plot_correlation_heatmap()` | 相关矩阵DataFrame | 合集帖 |

---

## 8. Pipeline编排

### 8.1 CLI接口

```bash
# 全流程一键跑
python -m pipeline.runner --strategy kdj --all

# 分步执行
python -m pipeline.runner --strategy kdj --stage backtest
python -m pipeline.runner --strategy kdj --stage analyze
python -m pipeline.runner --strategy kdj --stage xiaohongshu
python -m pipeline.runner --strategy kdj --stage wechat

# 多因子
python -m pipeline.runner --combine kdj,macd,oversold --all

# 调试
python -m pipeline.runner --strategy kdj --stage backtest --max-stocks 500
```

### 8.2 Stage执行逻辑

```python
# pipeline/runner.py
STAGE_ORDER = ["data", "factor", "signal", "backtest", "analyze", "xiaohongshu", "wechat"]

STAGE_DEPS = {
    "data": [],
    "factor": ["data"],
    "signal": ["factor"],
    "backtest": ["signal"],
    "analyze": ["backtest", "factor"],
    "xiaohongshu": ["analyze"],
    "wechat": ["analyze"],
}

def run(strategy_key: str, target_stage: str = "all", force: bool = False, **kwargs):
    """执行到目标Stage为止（含其所有依赖）。
    
    缓存策略：检查 stage_data/{stage}.meta.json 中的cache_key。
    若cache_key匹配（策略配置+代码版本未变），跳过该Stage。
    若不匹配或force=True，重新执行该Stage及其所有下游Stage。
    """
```

### 8.3 向后兼容

重构后的 `run/publish.py` 变成薄wrapper：

```python
# run/publish.py（重写后）
def publish(strategy_key: str, hold_days: int = 1):
    """兼容旧接口，内部调用pipeline。"""
    from pipeline.runner import run
    run(strategy_key, target_stage="all", hold_days=hold_days)
```

### 8.4 Pipeline 自动维护的协作文件（2026-05-09 增补）

为了让 Cowork（云端）"切过来就立刻知道项目当前状态"，pipeline runner 在 stage 边界和全流程结束时维护两个文件。**Cowork 不手动维护这两个文件**。

#### 8.4.1 output/ep{NN}-{key}/stage_status.json（每个 stage 完成后追加）

```json
{
  "ep": 11,
  "key": "rsi",
  "stages": {
    "data":         {"status": "done", "finished_at": "2026-05-09T14:00:00+08:00"},
    "factor":       {"status": "done", "finished_at": "2026-05-09T14:05:00+08:00"},
    "signal":       {"status": "done", "finished_at": "..."},
    "backtest":     {"status": "done", "finished_at": "..."},
    "analyze":      {"status": "done", "finished_at": "..."},
    "xiaohongshu":  {"status": "done", "finished_at": "..."},
    "cowork_brief": {"status": "done", "finished_at": "..."}
  }
}
```

失败时记录 `"status": "failed"` + `"error_summary"`。

#### 8.4.2 docs/cowork/PROJECT_STATE.md（cli.py 全流程结束时）

`pipeline/runner.py` 末尾调用 `update_project_state()`：

```python
def update_project_state(strategy_key: str, ep: int, finished_stages: list[str]) -> None:
    """更新 docs/cowork/PROJECT_STATE.md 顶部的 yaml 块。
    
    更新字段：
      - last_updated:        当前 ISO timestamp
      - current_active_ep:   本次 ep
      - data_ready_eps:      扫描 output/ 下所有含 cowork_brief.md 的 ep 列表
      - last_pipeline_run:   本次执行细节（strategy/ep/stages_completed/cowork_brief_ready）
    
    实现：
      - 用正则匹配文件顶部的 ```yaml ... ``` 块
      - 解析、修改、序列化回写
      - 不动文件其他部分（阶段总览表/Phase 2 候选等人类编辑内容保持原样）
    
    失败处理：
      - 自身报错只打印 WARNING，不抛异常（数据已生成更重要）
      - 文件锁：用 fcntl.LOCK_EX 防止并发跑多策略时互相覆盖
    """
```

#### 8.4.3 调用时机

```
cli.py
  ├─ 跑完每个 stage → 写 stage_status.json
  ├─ 全流程成功 → update_project_state(success=True)
  └─ 全流程失败 → update_project_state(success=False, failed_stage=...)
```

Cowork 启动写作流程时按以下顺序读：
1. `docs/cowork/PROJECT_STATE.md` 顶部 yaml 块 → 知道哪些 ep 数据已就绪
2. `output/ep{NN}-{key}/stage_status.json` → 知道指定 ep 的具体 stage 完成情况
3. `output/ep{NN}-{key}/cowork_brief.md` → 写作素材包

---

## 9. 迁移策略

### 9.1 文件迁移映射

| 旧位置 | 新位置 | 动作 |
|--------|--------|------|
| backtest/metrics.py | 保留 + analytics/metrics.py扩展 | 旧模块保留基础计算 |
| backtest/rolling_backtest.py | analytics/rolling.py | 迁移 |
| backtest/permutation_test.py | analytics/permutation.py | 迁移 |
| backtest/path_analysis.py | analytics/path_analysis.py | 迁移（auto_findings→content/shared/） |
| backtest/social_cards.py | content/xiaohongshu/cards.py | 迁移 |
| backtest/templates/ | content/xiaohongshu/templates/ | 迁移 |
| run/generate_post.py | content/xiaohongshu/post.py | 迁移 |
| run/post_scorer.py | content/xiaohongshu/scorer.py | 迁移 |
| 各signals/*.py | 保留，内部重构调用factors/ | 向后兼容 |

### 9.2 实施阶段

**阶段1: analytics/ — 指标+验证体系**
- 新建 analytics/ 模块
- 实现所有专业指标
- 迁移 rolling/permutation/path_analysis
- 新增 monte_carlo, robustness
- 可独立测试，不影响现有流程

**阶段2: signals/factors/ — 因子分离**
- 新建 factors/ 子包
- 从现有信号类提取因子计算
- 保持旧信号类接口兼容

**阶段3: content/ — 双轨渲染**
- 迁移小红书渲染代码
- 新建公众号渲染器
- NoteRx评分迁移

**阶段4: pipeline/ — 编排层**
- 实现 StrategyResult + Stage + Runner
- CLI入口
- 替换旧publish.py（保留兼容wrapper）

**阶段5: combiner/ — 多因子**
- IC检验 + 因子相关性
- 组合器（投票制+打分）
- 合集内容生成

### 9.3 Git分支策略

```
main (v1.0 tag, 当前代码)
  └── feat/v2-pipeline (重构分支)
        ├── 每个阶段完成后commit
        ├── 所有阶段完成 + 测试通过后
        └── 合并回 main → tag v2.0
```

### 9.4 测试要求

每个阶段完成后：
- 所有现有测试通过（`pytest tests/`）
- 新模块有独立单测
- 至少用 kdj 策略做端到端验证

---

## 10. 实现分工

- **Claude（架构+Review）：** 设计spec、写implementation plan、Review代码质量
- **DeepSeek V4（编码执行）：** 按plan逐task编写代码和测试
- **人工（最终验收）：** 确认功能正确、内容质量、发布

---

## 11. 风险与缓解

| 风险 | 缓解措施 |
|------|---------|
| 迁移过程中破坏v1功能 | 每阶段跑全量测试；v1代码有git tag可回滚 |
| 公众号排版难以自动化 | 先输出Markdown，排版手动处理 |
| Monte Carlo/稳健性检验耗时 | 默认1000次模拟，可配置；稳健性只检验核心参数 |
| 多因子组合信号稀疏 | 投票制min_votes可调；打分制不依赖信号触发 |
| DeepSeek编码质量不稳定 | Claude严格Review每个task |
