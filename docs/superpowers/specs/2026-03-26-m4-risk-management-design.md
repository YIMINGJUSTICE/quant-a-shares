# M4 风控层设计文档

**日期：** 2026-03-26
**状态：** 设计完成，待实施
**范围：** 单笔仓位计算 + 三级熔断 + 连续亏损保护

---

## 一、范围说明

M4 实现风险管理的核心计算逻辑，不含以下内容（推迟至 M5）：
- 集中度控制（同一申万行业 ≤40%，同一信号模块 ≤50%）——需要额外的行业分类数据

M4 输出 `List[SizedOrder]`，供 M5 回测引擎执行。M4 本身**无状态**，所有跨日状态（周盈亏、月盈亏、连续亏损次数）由调用方（M5）维护并传入。

---

## 二、文件结构

```
quant-a-shares/
├── risk/
│   ├── __init__.py       # 导出所有数据类
│   ├── circuit.py        # CircuitBreaker：熔断检查 + 状态更新
│   └── position.py       # PositionSizer：仓位计算主接口
└── tests/
    └── risk/
        ├── __init__.py
        ├── test_circuit.py
        └── test_position.py
```

---

## 三、数据结构（`risk/__init__.py`）

```python
from dataclasses import dataclass, field
from typing import List


@dataclass
class Position:
    code: str
    cost_price: float
    quantity: int        # 持仓股数（整手）
    days_held: int       # 持仓天数（买入次日起算为第1天）
    signal_type: str     # "A" / "B" / "C"


@dataclass
class Portfolio:
    net_value: float           # 账户净值（现金 + 持仓市值，元）
    positions: List[Position]  # 当前持仓列表


@dataclass
class RiskState:
    weekly_pnl_ratio: float = 0.0    # 本周已实现盈亏 / 净值（负数为亏）
    monthly_pnl_ratio: float = 0.0   # 本月已实现盈亏 / 净值
    consecutive_losses: int = 0       # 当前连续亏损笔数


@dataclass
class SizedOrder:
    code: str
    signal_type: str
    score: float
    size_yuan: float   # 建议买入金额（元）
```

---

## 四、数据流

```
M3a: List[SignalResult]
M2:  market_regime: str
     Portfolio + RiskState
          ↓
   CircuitBreaker.check(risk_state)
          → (allowed: bool, risk_ratio: float, reason: str)
          ↓
   PositionSizer.compute(signals, portfolio, market_regime, allowed, risk_ratio)
          → List[SizedOrder]
          ↓
   M5 回测引擎执行交易，平仓后调用：
   CircuitBreaker.update(risk_state, trade_pnl_ratio, week_reset, month_reset)
          → new RiskState（传入下一交易日）
```

---

## 五、CircuitBreaker（`risk/circuit.py`）

### 5.1 check 方法

```python
def check(self, risk_state: RiskState) -> Tuple[bool, float, str]:
    """
    检查当前风控状态，决定是否允许开仓及有效风险比例。

    Returns:
        (allowed, risk_ratio, reason)
        - allowed: 是否允许开新仓
        - risk_ratio: 有效单笔风险比例（占净值）
        - reason: 状态说明字符串
    """
```

**检查顺序（优先级由高到低，遇第一个触发立即返回）：**

| 优先级 | 触发条件 | 返回 |
|--------|---------|------|
| 1 | `monthly_pnl_ratio ≤ -0.10` | `(False, 0.0, "ACCOUNT_HALTED")` |
| 2 | `weekly_pnl_ratio ≤ -0.05` | `(False, 0.0, "STRATEGY_HALTED")` |
| 3 | `consecutive_losses ≥ 8` | `(False, 0.0, "ALERT_HALTED")` |
| 4 | `consecutive_losses ≥ 5` | `(False, 0.0, "CONSECUTIVE_PAUSED")` |
| 5 | `consecutive_losses ≥ 3` | `(True, 0.005, "RISK_REDUCED")` |
| 6 | 否则 | `(True, 0.010, "NORMAL")` |

### 5.2 update 方法

```python
@staticmethod
def update(
    risk_state: RiskState,
    trade_pnl_ratio: float,
    *,
    week_reset: bool = False,
    month_reset: bool = False,
) -> RiskState:
    """
    每笔交易平仓后调用，返回更新后的 RiskState（原对象不修改）。

    Args:
        risk_state:      当前风控状态
        trade_pnl_ratio: 本次交易盈亏 / 净值（正为盈，负为亏）
        week_reset:      True 表示新的一周开始（每周一调用前传入）
        month_reset:     True 表示新的一月开始（每月第一个交易日前传入）
    """
```

**更新规则：**
1. `week_reset=True` → `weekly_pnl_ratio` 先清零，再累加本次 `trade_pnl_ratio`
2. `month_reset=True` → `monthly_pnl_ratio` 先清零，再累加本次 `trade_pnl_ratio`
3. 否则两个 pnl 字段均累加 `trade_pnl_ratio`
4. `trade_pnl_ratio > 0` → `consecutive_losses = 0`（盈利清零）
5. `trade_pnl_ratio ≤ 0` → `consecutive_losses += 1`

---

## 六、PositionSizer（`risk/position.py`）

### 参数常量

```python
MAX_POSITIONS = 5                  # 最大同时持仓数
POSITION_LIMIT_NORMAL = 0.70       # 正常状态总仓位上限
POSITION_LIMIT_REDUCED = 0.35      # 降仓状态总仓位上限（REDUCED）
SINGLE_POSITION_MAX = 0.20         # 单笔仓位上限（占净值）
STOP_LOSS_RATIO = 0.03             # 止损幅度（用于理论仓位计算）
MIN_ORDER_SIZE = 10_000            # 最小开仓金额（元），低于此不开仓
```

### compute 方法

```python
def compute(
    self,
    signals: List[SignalResult],
    portfolio: Portfolio,
    market_regime: str,
    allowed: bool,
    risk_ratio: float,
) -> List[SizedOrder]:
    """
    给信号列表计算实际仓位，返回可执行的 SizedOrder 列表。

    Args:
        signals:       M3a 输出的信号列表（已通过 CommonFilter）
        portfolio:     当前持仓与净值
        market_regime: "NORMAL" / "REDUCED" / "PAUSED"
        allowed:       CircuitBreaker.check() 返回的 allowed
        risk_ratio:    CircuitBreaker.check() 返回的 risk_ratio

    Returns:
        按 score 降序排列的 SizedOrder 列表（仅包含实际可开仓的）
    """
```

**计算流程：**

```
1. allowed=False → 返回 []

2. 确定总仓位上限：
   NORMAL  → position_limit = net_value × POSITION_LIMIT_NORMAL (0.70)
   REDUCED → position_limit = net_value × POSITION_LIMIT_REDUCED (0.35)
   PAUSED  → 返回 []（不开新仓）

3. 当前持仓数 = len(portfolio.positions)
   若 ≥ MAX_POSITIONS → 返回 []

4. 已用仓位 = Σ(position.cost_price × position.quantity)
   可用资金 = position_limit - 已用仓位
   可用资金 ≤ 0 → 返回 []

5. 按 score 降序排列 signals

6. 遍历 signals（持仓数未满且可用资金 > 0）：
   理论仓位 = net_value × risk_ratio ÷ STOP_LOSS_RATIO
   单笔上限 = net_value × SINGLE_POSITION_MAX
   实际仓位 = min(理论仓位, 单笔上限, 可用资金)

   若 实际仓位 < MIN_ORDER_SIZE → 跳过（资金不足，不值得开仓）

   追加 SizedOrder(code, signal_type, score, size_yuan=实际仓位)
   可用资金 -= 实际仓位
   当前持仓数 += 1

7. 返回 List[SizedOrder]
```

**举例（净值100万，正常状态，已持仓2只各20万，risk_ratio=1%）：**
```
总仓位上限：100万 × 70% = 70万
已用仓位：40万
可用资金：30万
理论单笔：100万 × 1% ÷ 3% = 33.3万
单笔上限：100万 × 20% = 20万
实际仓位：min(33.3万, 20万, 30万) = 20万
```

---

## 七、测试策略

**核心原则：** 手工构造 Portfolio + RiskState，断言确定性结果。

### CircuitBreaker 测试（`test_circuit.py`，~10 个）

| 测试场景 | 验证点 |
|---------|-------|
| 月亏 ≥10% | `allowed=False, reason="ACCOUNT_HALTED"` |
| 周亏 ≥5%（月亏未触发） | `allowed=False, reason="STRATEGY_HALTED"` |
| 连续亏损 ≥8 次 | `allowed=False, reason="ALERT_HALTED"` |
| 连续亏损 5~7 次 | `allowed=False, reason="CONSECUTIVE_PAUSED"` |
| 连续亏损 3~4 次 | `allowed=True, risk_ratio=0.005, reason="RISK_REDUCED"` |
| 正常状态（连续亏损 <3） | `allowed=True, risk_ratio=0.010, reason="NORMAL"` |
| update：盈利后清零 | 新 state.consecutive_losses == 0 |
| update：亏损后递增 | 新 state.consecutive_losses == old + 1 |
| update：week_reset=True | 新 state.weekly_pnl_ratio == trade_pnl_ratio |
| update：month_reset=True | 新 state.monthly_pnl_ratio == trade_pnl_ratio |

### PositionSizer 测试（`test_position.py`，~10 个）

| 测试场景 | 验证点 |
|---------|-------|
| `allowed=False` | 返回 `[]` |
| 持仓数已达 MAX_POSITIONS | 返回 `[]` |
| 可用资金 < MIN_ORDER_SIZE | 返回 `[]` |
| NORMAL 状态正常开仓 | size_yuan = min(理论, 单笔上限, 可用) |
| REDUCED 状态仓位上限减半 | 可用资金基于 35% 上限计算 |
| PAUSED 状态 | 返回 `[]` |
| 多信号按 score 排序分配 | 高分先拿，到可用资金耗尽为止 |
| 连续亏损 3 次（risk_ratio=0.5%） | size_yuan ≈ 正常的一半 |
| 单笔上限 20% 约束生效 | size_yuan ≤ net_value × 0.20 |
| 开仓后持仓数恰好满5 → 后续信号不再分配 | 返回列表长度 ≤ 剩余可开仓数 |

---

## 八、与其他模块的接口关系

```
M2 MarketRegimeFilter.compute()   →  market_regime: str
M3a SignalA/B/C.compute()         →  List[SignalResult]
                                         ↓
                              CircuitBreaker.check(risk_state)
                                         ↓
                              PositionSizer.compute()
                                         ↓
                                List[SizedOrder]
                                         ↓
                              M5 回测引擎（下一里程碑）
                                         ↓
                       平仓后 CircuitBreaker.update() → 新 RiskState
```

M4 不依赖 M5，输出 `List[SizedOrder]` 即终点。
