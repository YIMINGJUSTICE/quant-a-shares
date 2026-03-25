# M3a 信号层（日线信号）设计文档

**日期：** 2026-03-25
**状态：** 设计完成，待实施
**范围：** 三个日线信号模块（A/B/C）+ 公共前置过滤器

---

## 一、范围说明

M3 拆分为两个子里程碑：

- **M3a（本文档）**：三个日线信号 + 公共前置过滤，纯日线逻辑，可独立回测
- **M3b（后续）**：盘面二次过滤（14:45分钟线量价 + 5分钟形态），依赖分钟线数据

**本期有意跳过（TODO，M5 回测前补充）：**
- 财报披露日 < 7天 → 跳过（需单独接入聚宽财报日历）
- 节假日前最后一个交易日 → 跳过（需完整交易日历）

---

## 二、文件结构

```
quant-a-shares/
├── signals/
│   ├── __init__.py          # 导出 SignalResult dataclass
│   ├── common_filter.py     # CommonFilter 类
│   ├── signal_a.py          # SignalA 类
│   ├── signal_b.py          # SignalB 类
│   └── signal_c.py          # SignalC 类
└── tests/
    └── signals/
        ├── __init__.py
        ├── test_common_filter.py
        ├── test_signal_a.py
        ├── test_signal_b.py
        └── test_signal_c.py
```

---

## 三、输出数据结构

定义在 `signals/__init__.py`，三个信号类统一使用：

```python
from dataclasses import dataclass
from datetime import date


@dataclass
class SignalResult:
    code: str           # 股票代码，如 "000001.XSHE"
    signal_type: str    # "A" / "B" / "C"
    score: float        # 0.0 ~ 1.0，越高优先级越高
    query_date: date    # 信号触发日期
```

---

## 四、数据输入接口

每个信号类的主方法统一签名：

```python
def compute(
    self,
    query_date: date,
    daily_bars: pd.DataFrame,   # 近60日日线数据（含当日），长格式
    market_regime: str,          # "NORMAL" / "REDUCED" / "PAUSED"
) -> List[SignalResult]
```

**`daily_bars` 格式（与 M1 DataPipeline 输出一致）：**

每行代表**一只股票在某一天**的数据（long format）：`index` 为日期（`pd.Timestamp`），`code` 列为股票代码，其余列为当日行情。多只股票 × 多日数据堆叠在同一 DataFrame 中，不做 pivot/wide 转换。

```
index: pd.Timestamp（日线日期）
columns:
  code          str     # 股票代码
  open          float
  close         float
  high          float
  low           float
  volume        float   # 成交量（股）
  money         float   # 成交额（元）
  high_limit    float   # 当日涨停价
  low_limit     float   # 当日跌停价
  is_paused     bool
  is_st         bool
  is_limit_up   bool
  is_limit_down bool
```

**调用约定：**
- 调用方（回测引擎）负责提供足够长的历史窗口（**建议 ≥ 85 个交易日**）。Signal B 需求最大：60 日趋势窗口 + 20 日 MA20 预热 = 80 日，加余量为 85 日；Signal C 的 MA60 在此窗口内有效。
- `daily_bars` 包含所有宇宙股票（沪深300 + 中证500），供截面排名使用
- 信号模块只做计算，不调用数据层 API

---

## 五、公共前置过滤器

### 文件：`signals/common_filter.py`

```python
class CommonFilter:
    def apply(
        self,
        query_date: date,
        daily_bars: pd.DataFrame,
        market_regime: str,
    ) -> List[str]:
        """
        返回当日通过所有前置过滤条件的股票代码列表。
        如果 market_regime == "PAUSED"，直接返回空列表。
        """
```

### 过滤条件（按顺序，任一失败即排除）

| # | 条件 | 实现方式 |
|---|------|---------|
| 1 | 市场环境非 PAUSED | `market_regime in ("NORMAL", "REDUCED")`，否则返回 `[]` |
| 2 | 当日未停牌 | `is_paused == False` |
| 3 | 非 ST / *ST | `is_st == False` |
| 4 | 当日任意时段未触及涨停（含触及后打开） | `high < high_limit`。`is_limit_up`（M1）仅标记 `close == high_limit`（收盘仍在涨停），无法覆盖"盘中触及后回落"；而 `high >= high_limit` 覆盖全部盘中触板情形，因此用 `high < high_limit` 排除。 |
| 5 | 近20日均成交额 ≥ 1亿 | 对 query_date 前20个交易日（含当日）的 money 列按 code 取均值 |
| 6 | ~~距财报日 < 7天~~ | **TODO** |
| 7 | ~~节假日前最后一日~~ | **TODO** |

---

## 六、Signal A：日内超跌反弹

### 文件：`signals/signal_a.py`

### 触发条件（同时满足，基于当日 + 近20日窗口）

1. 当日涨跌幅 ≤ -3%：`(close / prev_close - 1) <= -0.03`
2. 当日成交量 < 近20日均量 × 0.8：`volume < mean_vol_20 * 0.8`
3. 收盘价在当日价格区间后30%：`(close - low) / (high - low) <= 0.3`
4. 近5日累计涨幅 > -10%：`(close / close_5d_ago - 1) > -0.10`

### 评分公式

```
跌幅得分    = min(abs(当日涨跌幅) - 0.03, 0.05) / 0.05   # 3%~8% 线性映射到 0~1
缩量得分    = max(0, 1 - 当日成交量 / (近20日均量 × 0.8)) # 越缩量得分越高
趋势得分    = max(0, (近5日累计涨幅 + 0.10) / 0.10)       # -10%~0% 线性映射到 0~1

score = 跌幅得分 × 0.5 + 缩量得分 × 0.3 + 趋势得分 × 0.2
```

---

## 七、Signal B：均线支撑回踩

### 文件：`signals/signal_b.py`

### 触发条件（需近80日窗口，含MA20预热）

1. 近60日收盘价均在 MA20 上方（每日 close > 当日 MA20）。MA20 需要前20日数据，因此窗口前20日无法计算 MA20，这些日期的数据直接跳过（视为条件不满足）。实际要求 `daily_bars` 包含至少 80 个交易日（60日趋势窗口 + 20日 MA 预热）。
2. 当日最低价 ≤ MA20（`low <= ma20_today`）
3. 当日收盘价 > MA20（`close > ma20_today`）
4. 当日成交量 < 近10日均量 × 1.2（`volume < mean_vol_10 * 1.2`）
5. 距上次触及 MA20 > 10 个交易日（回溯历史，找最近一次 `low <= MA20` 的日期）

### 评分公式

```
均线斜率得分 = min((MA20今日 - MA20_20日前) / MA20_20日前 / 0.05, 1.0)
收盘偏离得分 = min((close - MA20) / MA20 / 0.02, 1.0)
缩量得分     = max(0, 1 - volume / (近10日均量 × 1.2))

score = 均线斜率得分 × 0.4 + 收盘偏离得分 × 0.3 + 缩量得分 × 0.3
```

---

## 八、Signal C：强势股短期回调

### 文件：`signals/signal_c.py`

### 触发条件（需截面数据 + 近85日窗口）

1. 近20日涨幅在 `daily_bars` 所有股票中前20%（截面排名，80th percentile）
2. 近3日回调幅度 -2% ~ -6%：`-0.06 <= (close / close_3d_ago - 1) <= -0.02`
3. 回调日（近3日）均成交量 < 上涨日（近20日中收益为正的交易日）均成交量
4. 当日收盘价 > MA60（`close > ma60_today`）。MA60 在传入的 `daily_bars` 窗口内计算，前60日无 MA60 值的行跳过（视为条件不满足）。调用方传入 ≥ 85 日数据可保证有效 MA60。
5. 近20日最大回撤 < 15%（`max_drawdown_20 < 0.15`）

**最大回撤计算：** `1 - min(close_window) / max(close_window)`（近20日收盘价窗口）

### 评分公式

```
动量得分     = min(近20日涨幅 / 0.20, 1.0)
回调质量得分 = max(0, 1 - abs(近3日回调 + 0.035) / 0.015)   # -3.5% 为最优
量能得分     = max(0, 1 - 回调日均量 / 上涨日均量)

score = 动量得分 × 0.4 + 回调质量得分 × 0.35 + 量能得分 × 0.25
```

---

## 九、测试策略

**核心原则：** 手工构造「决定性」数据，每个测试场景的数据恰好满足（或恰好不满足）某一条件，断言确定性结果。不依赖随机种子或真实行情。

### 测试工具函数（放在 `tests/signals/conftest.py`）

```python
def make_daily_bars(
    n_days: int,
    codes: List[str],
    base_price: float = 100.0,
    daily_returns: Optional[np.ndarray] = None,  # shape (n_days, n_codes)
    volume_ratio: float = 1.0,
    base_volume: float = 1e6,
) -> pd.DataFrame:
    """构造标准长格式 daily_bars，用于信号测试。"""
```

### 每个模块的测试覆盖目标

| 模块 | 测试场景 | 预计数量 |
|------|---------|---------|
| CommonFilter | PAUSED 返回空、各过滤条件独立排除、全部通过 | ~6 |
| Signal A | 触发+评分合理、每个条件的反例、边界值 | ~8 |
| Signal B | 触发+评分合理、每个条件的反例、上次触及距离 | ~8 |
| Signal C | 触发+评分合理、截面排名、每个条件的反例 | ~9 |
| **合计** | | **~31** |

---

## 十、与其他模块的接口关系

```
M1 DataPipeline.get_tradeable_bars()  →  提供 daily_bars 窗口
M2 MarketRegimeFilter.compute()       →  提供 market_regime 字符串
                                          ↓
                              CommonFilter.apply()
                                          ↓
              SignalA / SignalB / SignalC .compute()
                                          ↓
                              List[SignalResult]
                                          ↓
                           M4 风控层（下一里程碑）
```

M3a 不依赖 M4，输出 `List[SignalResult]` 即终点。
