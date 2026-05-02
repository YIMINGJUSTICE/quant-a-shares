# 尾盘选股策略重设计规格文档

**日期：** 2026-03-27
**状态：** 待实现
**替代：** 原 signals/signal_a.py (M3a 多信号体系)

---

## 背景与动机

原策略（signal_a.py）基于纯量价因子，10 天冒烟测试结果：

- 年化收益 -12.4%，胜率 23.5%，17 笔交易
- 根本缺陷：纯量价因子无市场结构依据，选股逻辑分散

**核心洞察：** T+1 制度下，尾盘（14:30–15:00）主力建仓意图最清晰，次日开盘平均溢价 +1.5%~+2.5%。结合严格筛选条件（市场结构 + 资金流向 + 趋势对齐），胜率可达 55–65%。

**设计原则：**
- 高确定性 > 高频率：5 次精准 > 50 次平庸
- 单一信号，AND 逻辑，条件全中才入场
- 不在周五买入（周末消息面风险）
- 数据源切换为 BaoStock（免费、无配额、覆盖 2006 至今）

---

## Section 1：架构概览

### 模块变化

| 模块 | 变化 |
|------|------|
| `data/bao_fetcher.py` | **新建**：BaoStock 数据获取层，替代 JQFetcher |
| `signals/eod_signal.py` | **新建**：统一尾盘选股信号，替代 signal_a.py |
| `backtest/__init__.py` | **修改**：TradeRecord 新增 sell_day_high / sell_day_open / intraday_upside / market_cap_b |
| `backtest/engine.py` | **修改**：新增 `simple_exit_mode` 参数，跳过 ExitTracker 和分钟数据，支持次日开盘出场 |
| `backtest/portfolio.py` | **修改**：close_position 支持新增字段（占位 0.0，由 engine 日末回填）|
| `run/smoke_test.py` | **修改**：切换数据源，使用 EODSignal，增加机会成本分析输出 |
| `signals/signal_a.py` | **保留不动**（不删除，便于对比）|

### 数据流

```
BaoFetcher
  └─→ daily_bars (所有A股，含 pctChg / turn / tradestatus / isST)
        └─→ EODSignal.compute(date, daily_bars)
              └─→ List[SignalResult]（通过全部条件的股票）
                    └─→ BacktestEngine (simple_exit_mode=True)
                          └─→ TradeRecord（当日生成，次日回填机会成本字段）
                                └─→ BacktestReport（含 intraday_upside 分析）
```

---

## Section 2：EODSignal 入场条件（AND 逻辑）

所有条件必须同时满足。

### 单位约定

- `pctChg`、`turn`：BaoStock 原始百分比单位（如涨 3% → `pctChg = 3.0`，换手 5% → `turn = 5.0`）
- 振幅（自行计算）：小数单位（如 7% → `0.07`）
- 所有阈值按各自单位书写，实现时不得混用

### 执行顺序（性能优化 + 除零防护）

条件按以下顺序执行（尽早排除，且市值计算晚于换手率过滤，防止 turn=0 除零）：

1. 条件 2：非停牌
2. 条件 3：非 ST
3. 条件 4：非周五
4. 条件 6：换手率 3%~12%（**此步之后** turn 必然 > 0，市值计算安全）
5. 条件 5：涨幅 +2%~+7%
6. 条件 8：振幅 < 7%
7. 条件 9：当日未涨停
8. 条件 7：量比 > 1.5
9. 条件 10：MA 多头排列
10. 条件 11：近 20 日有过涨停
11. 市值估算（过滤条件 1）

### 2.1 市场准入条件

| # | 条件 | 阈值 | 说明 |
|---|------|------|------|
| 1 | 流通市值 50~500亿 | 见 Section 2.4 | 在换手率过滤后计算 |
| 2 | 非停牌 | tradestatus == "1" | BaoStock 返回字符串 |
| 3 | 非ST/\*ST | isST == "0" | BaoStock 返回字符串 |
| 4 | 非周五 | date.weekday() != 4 | Python |

### 2.2 当日量价条件

| # | 条件 | 阈值（单位） | 说明 |
|---|------|-------------|------|
| 5 | 涨幅 | 2.0 ≤ pctChg ≤ 7.0（%） | 主力建仓区间 |
| 6 | 换手率 | 3.0 ≤ turn ≤ 12.0（%） | 活跃但不过热 |
| 7 | 量比 | volume / mean(volume, 近5日) > 1.5 | 需 5 日历史 |
| 8 | 振幅 | (high - low) / preclose < 0.07（小数） | 价格不剧烈震荡 |
| 9 | 当日未涨停（主板） | pctChg < 9.5（%） | 排除已封板（无法成交）；注意创业板/科创板涨停为 20%，但条件 5 上限 7% 已先行排除，此条在现有参数下冗余但保留语义清晰性 |

### 2.3 趋势条件

| # | 条件 | 说明 |
|---|------|------|
| 10 | MA 多头排列 | close 的 MA5 > MA10 > MA20，需至少 20 日历史 |
| 11 | 近 20 日有过涨停 | 过去 20 交易日内存在 pctChg ≥ 9.5（%） 的交易日，筛选有主力介入痕迹的股票 |

### 2.4 市值估算

**公式：** `market_cap_b = amount × 100 / turn / 1e8`（亿元）

推导：
- `amount`（元）= 成交额
- `turn`（%）= 当日换手率 = 当日成交股数 / 总流通股数
- 流通市值（元）= amount × 100 / turn
- 转换为亿元：除以 1e8

**过滤范围：** 50 ≤ market_cap_b ≤ 500（亿元）

**记录：** 买入时的 market_cap_b 存入 TradeRecord，回测后分析市值分布，决定是否收窄范围。

### 2.5 历史窗口要求

`EODSignal.compute(date, daily_bars)` 中，`daily_bars` 传入时必须包含 query_date 当日及之前 **至少 25 个交易日** 的数据（MA20 需 20 日 + 量比需 5 日 buffer）。

调用方（BaoFetcher / smoke_test）负责在拉数据时多拉 25 个交易日的 buffer，EODSignal 内部不自行拉数据。

当 rolling 计算结果为 NaN（历史不足）时，对应股票视为条件不满足（排除），不报错。

---

## Section 3：BaoFetcher 数据层

### 股票代码格式

- BaoStock 原生格式：`sh.600000`（沪市）、`sz.000001`（深市）、`bj.430047`（北交所）
- 北交所过滤：在 `get_all_a_shares()` 内部过滤，只返回 `sh.` 和 `sz.` 开头的代码
- EODSignal 和 BacktestEngine 统一使用 `sh.600000` / `sz.000001` 格式（与现有 JQ 格式不同，`run/smoke_test.py` 不再使用 JQ 格式）

### 接口设计

```python
class BaoFetcher:
    def get_daily_bars(
        self,
        codes: List[str],   # ["sh.600000", "sz.000001", ...]
        start: str,          # "YYYY-MM-DD"，需包含 25 日 buffer
        end: str,
    ) -> pd.DataFrame:
        """
        返回 DataFrame，index=RangeIndex，列：
        date(str), code(str), open, high, low, close, preclose,
        pctChg(float,%), turn(float,%), volume(float), amount(float,元),
        tradestatus(str), isST(str)

        BaoStock 返回的字段均为字符串，此方法负责转换为正确类型。
        缺失行（BaoStock 停牌日可能返回空）保留但 volume=0、pctChg=0。
        """

    def get_all_a_shares(self, date: str) -> List[str]:
        """
        返回该日期全部A股代码（仅沪深，不含北交所）。
        格式：["sh.600000", "sz.000001", ...]
        """

    def get_trading_calendar(self, start: str, end: str) -> List[date]:
        """返回 [start, end] 范围内的交易日列表"""
```

### 字段对照

| BaoStock 原始字段 | 含义 | 单位 | EODSignal 用途 |
|-----------------|------|------|---------------|
| pctChg | 涨跌幅 | % | 条件 5、9、11 |
| turn | 换手率 | % | 条件 6、市值估算 |
| volume | 成交量 | 股 | 量比计算 |
| amount | 成交额 | 元 | 市值估算 |
| tradestatus | 1=正常，0=停牌 | 字符串 | 条件 2 |
| isST | 1=ST，0=正常 | 字符串 | 条件 3 |
| preclose | 前收盘价 | 元 | 振幅计算 |

### 缓存策略

- 按 (start_date, end_date, codes_hash) 整批缓存为 `data/cache/bao_{start}_{end}_{hash}.parquet`
- 首次拉取后不再重新请求，回测可直接读缓存
- 股票宇宙（全A股）按交易日缓存为 `data/cache/universe_{date}.json`

---

## Section 4：出场逻辑

### 主策略：次日开盘无条件出场

```
T 日 14:30–15:00：EODSignal 触发
T+1 日 09:30：以开盘价卖出（不看盘，无条件）
```

### BacktestEngine 改造：simple_exit_mode

现有 `BacktestEngine.run()` 依赖 `intraday_filter_fn`、`data_fn`（分钟数据）、`market_regime_fn`，与新策略不兼容。

**方案：新增 `simple_exit_mode=False` 参数**

```python
def run(
    self,
    ...,
    simple_exit_mode: bool = False,              # 新增
    next_day_open_fn: Optional[Callable[[str, date], float]] = None,   # simple mode 用：取 T+1 开盘价
    daily_bar_fn: Optional[Callable[[str, date], pd.Series]] = None,   # simple mode 用：取 T+1 日线（含 high）
) -> BacktestResult:
```

当 `simple_exit_mode=True` 时：
- 跳过 ExitTracker（不需要分钟数据）
- 跳过 intraday_filter_fn（EODSignal 已内置所有过滤）
- 跳过 market_regime_fn（固定 NORMAL）
- 每日步骤 4 改为：对所有 active 持仓，若 hold_days ≥ 1，用 `next_day_open_fn(code, trading_day)` 取开盘价平仓，reason="next_open_exit"

### 机会成本字段的两步填充

`TradeRecord` 中的 `sell_day_high`、`intraday_upside` 在卖出时（开盘价）无法得知，需日末回填：

**步骤 1（平仓时）：** `portfolio.close_position()` 生成 TradeRecord，新增字段初始化为 `0.0`。

**步骤 2（当日日末）：** BacktestEngine 在 simple_exit_mode 下，当日所有交易完成后，遍历当天产生的 trades，查询 `daily_bar_fn(code, sell_date)` 取当日 high，回填：
```python
record.sell_day_open = record.sell_price   # 冗余字段，此处显式赋值
record.sell_day_high = float(daily_bar["high"])
record.intraday_upside = (record.sell_day_high - record.sell_price) / record.sell_price
```

### 扩展后的 TradeRecord

```python
@dataclass
class TradeRecord:
    # 原有字段（不变）
    code: str
    signal_type: str
    buy_date: date
    buy_price: float
    sell_date: date
    sell_price: float      # T+1 开盘价（实际成交价）
    exit_reason: str
    pnl_ratio: float

    # 新增字段（sell_day_* 由 engine 日末回填）
    sell_day_open: float = 0.0   # = sell_price（冗余，engine 日末回填）
    sell_day_high: float = 0.0   # T+1 当日最高价（engine 日末回填）
    intraday_upside: float = 0.0 # (sell_day_high - sell_price) / sell_price（engine 日末回填）
    market_cap_b: float = 0.0    # 买入时流通市值（亿元）
```

**分析价值：**
回测后统计 `intraday_upside` 分布：
- 若中位数 > 2%：开盘出场损失明显，考虑引入日内条件出场
- 若中位数 < 1%：开盘出场已接近最优，维持简单策略

---

## Section 5：回测参数

| 参数 | 值 |
|------|---|
| 初始资金 | 100 万 |
| 单笔仓位 | 总资金的 10%（最多同时持仓 10 只） |
| 买入成本 | 0.03%（万三）|
| 卖出成本 | 0.13%（含印花税）|
| 回测周期 | 2022-01-01 ~ 2024-12-31（3年）|
| 数据源 | BaoStock |
| 股票宇宙 | 全 A 股（仅沪深，北交所在 BaoFetcher 层过滤）|

---

## Section 6：验收标准

### 功能验收

- [ ] BaoFetcher 能正确获取任意股票任意日期范围的日线数据，字段类型正确
- [ ] `get_all_a_shares()` 不返回北交所代码（bj. 前缀）
- [ ] EODSignal 在给定日期返回通过全部条件的股票列表，空结果时返回 `[]` 不报错
- [ ] TradeRecord 新增字段正确回填（sell_day_high > 0，intraday_upside 有意义）
- [ ] market_cap_b 单位为亿元（50~500 亿范围内的股票能正常过滤）
- [ ] 回测报告包含 intraday_upside 分布统计（中位数、均值、>2% 占比）

### 性能验收

- [ ] 全市场（~5000只）单日信号计算 < 5 秒
- [ ] 3 年完整回测（~700 交易日）< 10 分钟

### 结果验收（最低标准）

- [ ] 胜率 ≥ 50%
- [ ] 年化收益 > 0%
- [ ] intraday_upside 中位数有记录（无论大小，用于下一步决策）

---

## 实现顺序

1. `data/bao_fetcher.py` — BaoFetcher 类 + 缓存（含北交所过滤、类型转换）
2. `backtest/__init__.py` — TradeRecord 新增 4 个字段（带默认值 0.0）
3. `backtest/engine.py` — 新增 simple_exit_mode，两步填充机会成本字段
4. `signals/eod_signal.py` — EODSignal 类（全部条件，按执行顺序）
5. `run/smoke_test.py` — 切换 BaoStock + EODSignal，增加分析输出
6. 回测报告增加 intraday_upside 分析（report.py 或单独分析脚本）
