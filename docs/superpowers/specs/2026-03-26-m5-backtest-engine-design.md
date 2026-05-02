# M5 回测引擎设计文档

**日期：** 2026-03-26
**状态：** 设计完成，待实施
**范围：** 历史回测引擎——逐日驱动、分钟级出场模拟、交易记录、净值曲线、统计指标

---

## 一、范围说明

M5 是整个策略系统的「胶水层」：它调用 M1–M4 的所有模块，驱动历史回测，产出可量化的验证结果。

**有意排除（不在 M5 范围内）：**

| 排除项 | 原因 | 负责方 |
|--------|------|--------|
| 图表 / 可视化 | M5 专注逻辑正确性 | M6 |
| 三阶段验证（样本内/外/压力测试）| 基于 M5 输出再分析 | M6 |
| 实盘接入 | 需要 XTP Gateway | M8 |
| 行业集中度控制 | 需要申万行业数据 | 本期简化 |

---

## 二、文件结构

```
quant-a-shares/
├── backtest/
│   ├── __init__.py          # 导出 BacktestEngine, BacktestResult
│   ├── engine.py            # BacktestEngine：逐日主循环
│   ├── portfolio.py         # PortfolioState：现金/持仓状态机
│   ├── exit_tracker.py      # ExitTracker：分钟级出场模拟（无状态）
│   └── metrics.py           # MetricsCalculator：统计指标（无状态）
tests/backtest/
│   ├── conftest.py          # 共享 fixture（fake K线工厂函数）
│   ├── test_engine.py       # BacktestEngine 集成测试
│   ├── test_portfolio.py    # PortfolioState 单元测试
│   ├── test_exit_tracker.py # ExitTracker 单元测试（~12个）
│   └── test_metrics.py      # MetricsCalculator 单元测试（~6个）
```

---

## 三、数据结构

### 3.1 输出数据类

```python
@dataclass
class TradeRecord:
    code: str
    signal_type: str          # "A" / "B" / "C"
    buy_date: date
    buy_price: float          # 含成本（×1.0013）
    sell_date: date
    sell_price: float         # 含成本（×0.9977）
    exit_reason: str          # "trailing" / "stop_loss" / "hard_exit" / "limit_down_exit"
    pnl_ratio: float          # (sell_price - buy_price) / buy_price

@dataclass
class BacktestResult:
    trades: List[TradeRecord]
    daily_nav: pd.Series      # index=date, value=净值（初始=1.0）
    metrics: Dict[str, float] # win_rate, annual_return, max_drawdown, sharpe, pnl_ratio, trade_count
    by_signal: Dict[str, Dict[str, float]]  # 按信号类型分组的指标
```

### 3.2 内部持仓状态

```python
@dataclass
class OpenPosition:
    code: str
    signal_type: str
    buy_date: date
    buy_price: float          # 含成本
    shares: int               # 持仓股数
    peak_price: float         # 历史最高价（追踪止盈用，engine 跨日维护）
    trailing_activated: bool  # 追踪止盈是否已激活
    hold_days: int            # 持仓天数（买入次日计为第1日）
    status: str               # "active" / "limit_down_pending"
```

---

## 四、各类接口

### 4.1 BacktestEngine（`engine.py`）

主循环，无状态存储，接受所有参数后运行回测。

```python
class BacktestEngine:
    def __init__(self, params: dict):
        """
        params 来自 config/params.yaml，包含：
        - initial_cash: 初始资金（元）
        - buy_cost_rate: 买入成本率（默认 0.0013）
        - sell_cost_rate: 卖出成本率（默认 0.0023）
        - stop_loss_rate: 止损比例（默认 0.03）
        - trailing_activate_rate: 追踪激活线（默认 0.01）
        - trailing_pullback_rate: 追踪回撤触发（默认 0.005）
        - hard_exit_hold_days: 兜底清仓持仓日（默认 3）
        - volume_confirm_ratio: 追踪止盈放量确认阈值（默认 1.0，即 > 近5根均量）
        """

    def run(
        self,
        start_date: date,
        end_date: date,
        trading_days: List[date],
        signal_fn: Callable[[date], List[SignalResult]],
        intraday_filter_fn: Callable[[List[str], date], List[str]],
        market_regime_fn: Callable[[date], str],
        risk_fn: Callable[[List[str], date, PortfolioSnapshot], List[SizedOrder]],
        data_fn: Callable[[str, date], Tuple[pd.DataFrame, pd.DataFrame]],
        prev_close_fn: Callable[[str, date], float],
    ) -> BacktestResult:
        """
        逐日驱动回测。

        signal_fn: 返回当日 M3a+M3b 过滤后的 codes
        intraday_filter_fn: 对 codes 执行 M3b 盘面过滤
        market_regime_fn: 返回当日市场状态 "NORMAL"/"REDUCED"/"PAUSED"
        risk_fn: 调用 M4，返回带仓位的 SizedOrder 列表
        data_fn: 返回 (min1_bars, min5_bars)，按需加载
        prev_close_fn: 返回昨日收盘价
        """
```

**逐日主循环逻辑（伪代码）：**

```
for each trading_day in [start_date, end_date]:
    1. 处理昨日 limit_down_pending 持仓
       → 以当日开盘价强制成交（exit_reason="limit_down_exit"）
       → portfolio.close_position()

    2. 递增所有 active 持仓的 hold_days（+1）
       → portfolio.increment_hold_days(code) for each active position
       → 在 simulate_day 前完成，确保当日使用最新值

    3. 获取当日信号（signal_fn + intraday_filter_fn）
       → 市场状态过滤（PAUSED 跳过开仓）

    4. 对有信号或有持仓的股票加载分钟数据（data_fn）

    5. 对每个 active 持仓运行 ExitTracker.simulate_day()
       → 更新 peak_price, trailing_activated
       → 若出场：记录 TradeRecord，portfolio.close_position()
       → 若当日收于跌停未出场：portfolio.update_position_state(status="limit_down_pending")

    6. 对通过过滤的信号调用 risk_fn 获得 SizedOrder
       → portfolio.open_position()（买入日 hold_days=0）

    7. 取当日仍持仓股的最后一根1分钟bar收盘价作为估值价
       → closing_prices = {code: last_min1_bar.close for code in remaining_positions}
       → daily_nav[trading_day] = portfolio.nav(closing_prices)
```

**连续跌停处理：** 若 limit_down_pending 持仓在次日步骤 1 处理时，次日开盘仍封板跌停（识别为开盘价 == 跌停价），仍以该价成交出场（不再循环等待）。本期假设沪深300/500极少出现多日连续跌停，此情形概率极低。

### 4.2 PortfolioState（`portfolio.py`）

```python
class PortfolioState:
    def __init__(self, initial_cash: float): ...

    def open_position(self, order: SizedOrder, buy_price_raw: float,
                      buy_cost_rate: float, buy_date: date) -> OpenPosition:
        """扣除现金，新增持仓，返回 OpenPosition 对象。"""

    def close_position(self, code: str, sell_price_raw: float,
                       sell_cost_rate: float, sell_date: date,
                       exit_reason: str) -> TradeRecord:
        """平仓，回收现金，返回 TradeRecord。"""

    def increment_hold_days(self, code: str) -> None:
        """engine 在每日步骤2（simulate_day之前）直接递增持仓天数。"""

    def update_position_state(self, code: str,
                              peak_price: float,
                              trailing_activated: bool,
                              status: str) -> None:
        """engine 在每日步骤5结束后更新追踪止盈状态和跌停标记（不含 hold_days）。"""

    def nav(self, current_prices: Dict[str, float]) -> float:
        """当前净值 = 现金 + Σ(持仓 × 当前价格)。"""

    @property
    def positions(self) -> Dict[str, OpenPosition]: ...
    @property
    def cash(self) -> float: ...
```

### 4.3 ExitTracker（`exit_tracker.py`）

无状态。每日调用一次，逐分钟扫描已收盘 bar 决定是否出场。

```python
class ExitTracker:
    def simulate_day(
        self,
        position: OpenPosition,
        min1_bars: pd.DataFrame,   # 当日该股1分钟K线（09:30~14:59）
        min5_bars: pd.DataFrame,   # 当日该股5分钟K线
        params: dict,
    ) -> Tuple[Optional[ExitEvent], float, bool]:
        """
        返回：
        - ExitEvent（含 exit_price, exit_reason, exit_time）或 None（当日未出场）
        - new_peak_price（更新后的历史最高）
        - new_trailing_activated（更新后的激活状态）
        """
```

**分钟级扫描逻辑（时间戳 09:30 ~ 14:55）：**

```
for each 1min bar (chronological, using closed bars only):

    # 优先级1：兜底清仓（最高优先级）：持仓第3日 14:55 市价清仓
    if hold_days >= hard_exit_hold_days and bar.time == 14:55:
        return ExitEvent(price=bar.close, reason="hard_exit", ...)

    # 优先级2：止损检查（在追踪激活前后均运行）
    if bar.close <= position.buy_price * (1 - stop_loss_rate):
        return ExitEvent(price=bar.close, reason="stop_loss", ...)

    # 更新 peak_price（仅在止损未触发后才更新）
    peak_price = max(peak_price, bar.high)

    # 优先级3：追踪止盈激活后的出场
    if trailing_activated:
        pullback = (peak_price - bar.close) / peak_price
        if pullback > trailing_pullback_rate:
            # 三条件同时满足才出场
            if _confirm_trailing_exit(bar, min5_bars, params):
                return ExitEvent(price=bar.close, reason="trailing", ...)

    # 追踪止盈激活线检查
    if not trailing_activated:
        if bar.close >= position.buy_price * (1 + trailing_activate_rate):
            trailing_activated = True

return None, peak_price, trailing_activated
```

**追踪出场三条件确认（`_confirm_trailing_exit`）：**

```
条件1：峰值回落 > trailing_pullback_rate（已在主循环判断）
条件2：当前1分钟 bar 的收盘价 < 5分钟K线在该时刻的 MA5
        → 取截至当前时刻的最新一根5分钟K线的 MA5
条件3：当前1分钟 bar 成交量 > 近5根1分钟均量 × volume_confirm_ratio
        （volume_confirm_ratio 默认 1.0，即当前量超过近5根均量即视为放量）
        （防止阴跌假突破；该参数可在 params 中调整）

三条件全部满足才触发出场。
```

### 4.4 MetricsCalculator（`metrics.py`）

无状态，接受 TradeRecord 列表和 daily_nav Series，返回统计结果。

```python
class MetricsCalculator:
    def compute(
        self,
        trades: List[TradeRecord],
        daily_nav: pd.Series,
        risk_free_rate: float = 0.02,
    ) -> Tuple[Dict[str, float], Dict[str, Dict[str, float]]]:
        """
        返回：
        - overall_metrics: {
            win_rate, annual_return, max_drawdown,
            sharpe_ratio, pnl_ratio, trade_count
          }
        - by_signal: {
            "A": {win_rate, trade_count, avg_pnl},
            "B": {...},
            "C": {...}
          }
        """
```

**指标定义：**

| 指标 | 计算方式 |
|------|---------|
| win_rate | 盈利笔数（pnl_ratio > 0）/ 总笔数 |
| annual_return | (final_nav / 1.0) ^ (252 / 交易日数) - 1 |
| max_drawdown | max((peak_nav - valley_nav) / peak_nav) over daily_nav |
| sharpe_ratio | (年化收益 - risk_free_rate) / 年化波动率；波动率=日收益率标准差×√252 |
| pnl_ratio | 平均盈利笔的 pnl_ratio / abs(平均亏损笔的 pnl_ratio) |
| trade_count | len(trades) |

---

## 五、出场逻辑完整说明

### 5.1 出场优先级

```
1. 兜底清仓（最高优先级）：hold_days >= 3，当日 14:55 强制出场
2. 止损：close ≤ buy_price × 0.97，任意分钟触发
3. 追踪止盈：激活后，三条件同时满足触发
```

注：止损检查在追踪激活后依然运行（防止极端行情下止盈未触发但跌破止损线）。

### 5.2 跌停处理（简化）

- 若当日14:55时 `close == limit_down_price`（即当日收于跌停）且持仓未出场：
  - 设置 `position.status = "limit_down_pending"`
  - 次日开盘以开盘价强制成交（`exit_reason = "limit_down_exit"`）
- 不模拟跌停板打开时刻的精确竞价（沪深300/500跌停概率极低）

### 5.3 持仓日计算

- 买入当日（14:45执行）计为 hold_days = 0
- 次日开始计为 hold_days = 1
- hold_days = 3 时触发兜底清仓（买入后最多持有4个自然交易日）

---

## 六、成本模型

| 方向 | 成本率 | 组成 |
|------|--------|------|
| 买入 | +0.13% | 佣金 0.03% + 滑点 0.10% |
| 卖出 | -0.23% | 佣金 0.03% + 印花税 0.10% + 滑点 0.10% |

实际成交价：
- `actual_buy_price = raw_price × (1 + 0.0013)`
- `actual_sell_price = raw_price × (1 - 0.0023)`

---

## 七、数据加载策略

### 按需加载（on-demand）

每日只加载「当日有信号的股票」+「当日有持仓的股票」的1分钟和5分钟数据。

```python
# 每日需要加载数据的股票集合
stocks_needed = set(signal_codes) | set(open_position_codes)

# 通过 data_fn 逐只加载（依赖 M1 Parquet 缓存）
for code in stocks_needed:
    min1, min5 = data_fn(code, trading_day)
```

优点：内存友好，沪深800股票不会全量预加载。
依赖：M1 Parquet 缓存已预先下载（回测前需批量缓存数据）。

---

## 八、接口关系图

```
M3a (日线信号)    →  BacktestEngine.run() signal_fn
M3b (盘面过滤)    →  BacktestEngine.run() intraday_filter_fn
M2  (市场状态)    →  BacktestEngine.run() market_regime_fn
M4  (风控仓位)    →  BacktestEngine.run() risk_fn
M1  (分钟数据)    →  BacktestEngine.run() data_fn / prev_close_fn
                         ↓
                  BacktestEngine (逐日主循环)
                    ├── PortfolioState  (现金/持仓状态机)
                    ├── ExitTracker     (分钟级出场模拟, 无状态)
                    └── MetricsCalculator (统计指标, 无状态)
                         ↓
                  BacktestResult
                    ├── trades: List[TradeRecord]
                    ├── daily_nav: pd.Series
                    └── metrics: Dict[str, float]
```

---

## 九、测试策略

### 单元测试（~20个，离线假数据）

**ExitTracker（~12个）**

| 测试场景 | 验证点 |
|---------|--------|
| 止损：close 跌破 buy×0.97 | ExitEvent reason="stop_loss" |
| 激活线：close 达到 buy×1.01 | trailing_activated=True |
| 追踪未激活时不触发三条件 | 返回 None |
| 三条件全满足 | ExitEvent reason="trailing" |
| 三条件之一不满足（无放量）| 返回 None |
| 兜底清仓：hold_days=3，14:55 | ExitEvent reason="hard_exit" |
| 兜底清仓优先于追踪 | reason="hard_exit"，非"trailing" |
| 跌停处理：14:55仍跌停 | 返回 None（下一日处理） |
| peak_price 正确更新 | 返回值中 new_peak_price 为历史最高 |
| 极端行情：激活后反向跌破止损 | reason="stop_loss"（止损仍生效）|

**PortfolioState（~5个）**

| 测试场景 | 验证点 |
|---------|--------|
| 开仓后现金减少，持仓增加 | cash 和 positions 正确 |
| 平仓后持仓清除，现金回收 | positions 不含该 code |
| nav() 含未实现盈亏 | 持仓市值用传入的 current_prices |
| 买入成本率正确嵌入 buy_price | actual_buy_price = raw × 1.0013 |
| 卖出成本率正确嵌入 sell_price | actual_sell_price = raw × 0.9977 |

**MetricsCalculator（~5个）**

| 测试场景 | 验证点 |
|---------|--------|
| 全胜笔数 → win_rate=1.0 | 100% 胜率 |
| 全败 → win_rate=0.0 | 0% 胜率 |
| max_drawdown 峰谷计算 | 用已知净值序列验证公式 |
| sharpe_ratio 正确计算 | 含 risk_free_rate 扣除 |
| by_signal 分组正确 | 三种信号各自统计 |

### 集成测试（`@pytest.mark.integration`，1~2个）

使用真实 Parquet 缓存数据，运行单日回测：
- 验证整个引擎流程端到端跑通
- 验证 BacktestResult 结构正确
- 不验证具体盈亏数字（依赖市场行情）

---

## 十、关键设计决策

这些选择对回测结果有重大影响，修改前必须重新评估：

| 决策点 | 选择 | 备选方案 | 影响 |
|--------|------|---------|------|
| 输出范围 | 纯引擎（交易记录+日净值+统计），不含图表 | 内置可视化 | 图表放 M6；M5 专注逻辑正确性 |
| 1分钟数据加载 | 按日按需加载（每日只加载当日有信号/有持仓的股） | 全量预加载 | 内存友好，速度略慢；依赖 M1 Parquet 缓存 |
| 跌停处理 | 简化：跌停日记录"等待"，次日以开盘价成交 | 精确模拟跌停板打开时刻 | 沪深300/500大盘股跌停概率极低，影响微乎其微；后续可升级 |
| 架构模式 | 分层 OOP（engine/portfolio/exit_tracker/metrics 四个类） | 单文件过程式 / 事件驱动 | 各类可独立测试；与 M1-M4 风格一致 |
| ExitTracker 状态 | 无状态（peak_price/trailing_activated 由 engine 跨日维护） | ExitTracker 自持状态 | 与 M1-M4 无状态设计一致，更易测试 |
| 追踪止盈条件 | 三条同时满足：峰值回落>0.5% + 5分钟MA跌破 + 当前1分钟bar放量 | 仅价格条件 | 严格条件减少假信号；复杂度上升 |
| 买入成本 | +0.13%（佣金0.03% + 滑点0.10%） | 不含成本 | 影响实际盈亏比；胜率平衡点约62% |
| 卖出成本 | -0.23%（佣金0.03% + 印花税0.10% + 滑点0.10%） | 不含成本 | 同上 |
| 兜底清仓日 | 持仓第3日14:55市价清仓（买入次日计为第1日） | 第2日/第4日 | 最多持仓4个自然交易日；降低隔夜风险 |
