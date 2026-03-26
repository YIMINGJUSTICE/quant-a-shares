# M4 风控层实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 实现风控层核心逻辑：单笔仓位计算、三级熔断检查、连续亏损保护，输出 `List[SizedOrder]`。

**Architecture:** 两个无状态类（CircuitBreaker + PositionSizer）+ 四个数据类（Position/Portfolio/RiskState/SizedOrder）。CircuitBreaker 检查是否允许开仓及有效风险比例，PositionSizer 接收信号列表并输出带仓位的订单。跨日状态（周/月盈亏、连续亏损）由调用方（M5）维护并传入，M4 不持有任何可变状态。

**Tech Stack:** Python 3.9+, dataclasses, pytest, 无外部依赖

---

## 文件结构

| 文件 | 动作 | 职责 |
|------|------|------|
| `risk/__init__.py` | 新建 | 四个数据类：Position, Portfolio, RiskState, SizedOrder |
| `risk/circuit.py` | 新建 | CircuitBreaker：check() + update() |
| `risk/position.py` | 新建 | PositionSizer：compute() |
| `tests/risk/__init__.py` | 新建 | 测试包入口 |
| `tests/risk/test_circuit.py` | 新建 | CircuitBreaker 测试（~14 个） |
| `tests/risk/test_position.py` | 新建 | PositionSizer 测试（~11 个） |

---

## 项目背景（供子 Agent 理解上下文）

- **工作目录：** `~/PycharmProjects/quant-a-shares/`
- **激活 venv：** `source venv/bin/activate`（每次运行 pytest 前必须激活）
- **已完成模块：** M1（数据层）、M2（市场环境过滤）、M3a（三个日线信号）
- **M3a 输出：** `signals.SignalResult` dataclass（code, signal_type, score, query_date）
- **M4 规范文档：** `docs/superpowers/specs/2026-03-26-m4-risk-management-design.md`
- **代码风格：** 注释中文，类型注解用 `from typing import List, Tuple`，遵循 PEP 8
- **测试命令：** `source venv/bin/activate && pytest tests/risk/ -v`
- **分支：** `feature/m1-data-infrastructure`

---

### Task 1：初始化目录 + 数据类

**Files:**
- Create: `risk/__init__.py`
- Create: `tests/risk/__init__.py`

- [ ] **Step 1：创建 `tests/risk/__init__.py`（空文件）**

```bash
mkdir -p tests/risk && touch tests/risk/__init__.py
```

- [ ] **Step 2：创建 `risk/__init__.py`，定义四个数据类**

```python
# risk/__init__.py
from dataclasses import dataclass
from typing import List


@dataclass
class Position:
    """单只持仓记录。current_price 由 M5 在每日收盘后填入。"""
    code: str
    cost_price: float     # 买入均价（元/股）
    current_price: float  # 当日收盘价（元/股），用于计算持仓市值
    quantity: int         # 持仓股数（整手）
    days_held: int        # 持仓天数（买入次日起算为第1天）
    signal_type: str      # "A" / "B" / "C"


@dataclass
class Portfolio:
    """账户当前状态快照。net_value 须在每日收盘后更新。"""
    net_value: float           # 账户净值（现金 + 持仓市值，元）
    positions: List[Position]  # 当前持仓列表（空列表代表空仓）


@dataclass
class RiskState:
    """跨日风控状态，由 M5 回测引擎维护并传入。"""
    weekly_pnl_ratio: float = 0.0    # 本周已实现盈亏 / 净值（负数为亏）
    monthly_pnl_ratio: float = 0.0   # 本月已实现盈亏 / 净值
    consecutive_losses: int = 0       # 当前连续亏损笔数


@dataclass
class SizedOrder:
    """带仓位的买入订单，M4 输出给 M5 执行。"""
    code: str
    signal_type: str
    score: float
    size_yuan: float   # 建议买入金额（元）
```

- [ ] **Step 3：写一个冒烟测试验证 import 正常**

新建 `tests/risk/test_circuit.py`，先只写一个 import 测试：

```python
# tests/risk/test_circuit.py
from risk import Position, Portfolio, RiskState, SizedOrder


def test_imports():
    """验证数据类可以正常导入和实例化。"""
    state = RiskState()
    assert state.weekly_pnl_ratio == 0.0
    assert state.consecutive_losses == 0

    pos = Position(
        code="000001.XSHE",
        cost_price=100.0,
        current_price=98.0,
        quantity=1000,
        days_held=1,
        signal_type="A",
    )
    assert pos.code == "000001.XSHE"
```

- [ ] **Step 4：运行并确认通过**

```bash
source venv/bin/activate && pytest tests/risk/test_circuit.py::test_imports -v
```

Expected: `1 passed`

- [ ] **Step 5：提交**

```bash
git add risk/__init__.py tests/risk/__init__.py tests/risk/test_circuit.py
git commit -m "feat(risk): 初始化 risk 模块目录与数据类"
```

---

### Task 2：CircuitBreaker.check()

**Files:**
- Create: `risk/circuit.py`
- Modify: `tests/risk/test_circuit.py`

- [ ] **Step 1：在 `test_circuit.py` 中追加所有 check 测试（保留 test_imports）**

```python
# 在 test_circuit.py 末尾追加以下内容
import pytest
from risk.circuit import CircuitBreaker


@pytest.fixture
def cb():
    return CircuitBreaker()


# ── check() 测试 ───────────────────────────────────────────

def test_check_account_halted_at_boundary(cb):
    """月亏恰好 -10%（含临界值），触发账户级熔断。"""
    state = RiskState(monthly_pnl_ratio=-0.10, weekly_pnl_ratio=0.0, consecutive_losses=0)
    allowed, ratio, reason = cb.check(state)
    assert not allowed
    assert ratio == 0.0
    assert reason == "ACCOUNT_HALTED"


def test_check_account_halted_exceeds(cb):
    """月亏超过 -10%，触发账户级熔断。"""
    state = RiskState(monthly_pnl_ratio=-0.11)
    allowed, _, reason = cb.check(state)
    assert not allowed
    assert reason == "ACCOUNT_HALTED"


def test_check_strategy_halted_at_boundary(cb):
    """周亏恰好 -5%（月亏未触发），触发策略级熔断。"""
    state = RiskState(monthly_pnl_ratio=-0.01, weekly_pnl_ratio=-0.05, consecutive_losses=0)
    allowed, _, reason = cb.check(state)
    assert not allowed
    assert reason == "STRATEGY_HALTED"


def test_check_alert_halted_at_boundary(cb):
    """连续亏损恰好 8 次，触发警报熔断。"""
    state = RiskState(consecutive_losses=8)
    allowed, _, reason = cb.check(state)
    assert not allowed
    assert reason == "ALERT_HALTED"


def test_check_consecutive_paused_at_boundary(cb):
    """连续亏损恰好 5 次，暂停交易（非最高级别）。"""
    state = RiskState(consecutive_losses=5)
    allowed, _, reason = cb.check(state)
    assert not allowed
    assert reason == "CONSECUTIVE_PAUSED"


def test_check_risk_reduced_at_3(cb):
    """连续亏损恰好 3 次，风险降低至 0.5%，仍允许开仓。"""
    state = RiskState(consecutive_losses=3)
    allowed, ratio, reason = cb.check(state)
    assert allowed
    assert ratio == pytest.approx(0.005)
    assert reason == "RISK_REDUCED"


def test_check_risk_reduced_at_4(cb):
    """连续亏损 4 次（3~4 区间），仍为 RISK_REDUCED。"""
    state = RiskState(consecutive_losses=4)
    allowed, ratio, reason = cb.check(state)
    assert allowed
    assert ratio == pytest.approx(0.005)
    assert reason == "RISK_REDUCED"


def test_check_normal(cb):
    """正常状态（连续亏损 < 3，无熔断），返回 NORMAL。"""
    state = RiskState(monthly_pnl_ratio=0.01, weekly_pnl_ratio=0.02, consecutive_losses=2)
    allowed, ratio, reason = cb.check(state)
    assert allowed
    assert ratio == pytest.approx(0.010)
    assert reason == "NORMAL"
```

- [ ] **Step 2：运行确认测试失败（CircuitBreaker 尚未实现）**

```bash
source venv/bin/activate && pytest tests/risk/test_circuit.py -v -k "not test_imports"
```

Expected: 多个 `ImportError` 或 `FAILED`

- [ ] **Step 3：创建 `risk/circuit.py`，实现 CircuitBreaker.check()**

```python
# risk/circuit.py
from typing import Tuple

from risk import RiskState

# 熔断阈值常量
WEEKLY_CIRCUIT = 0.05         # 周回撤触发阈值
MONTHLY_CIRCUIT = 0.10        # 月回撤触发阈值
ALERT_LOSS_COUNT = 8          # 连续亏损触发警报
PAUSE_LOSS_COUNT = 5          # 连续亏损暂停交易
REDUCE_LOSS_COUNT = 3         # 连续亏损降低风险比例
RISK_RATIO_NORMAL = 0.010     # 正常状态单笔风险比例
RISK_RATIO_REDUCED = 0.005    # 连续亏损 ≥3 次时的降低风险比例


class CircuitBreaker:
    """
    熔断检查器：无状态，输入 RiskState，输出是否允许开仓及有效风险比例。
    优先级由高到低逐级检查，遇到第一个触发条件立即返回。
    """

    def check(self, risk_state: RiskState) -> Tuple[bool, float, str]:
        """
        检查当前风控状态，决定是否允许开仓及有效风险比例。

        Returns:
            (allowed, risk_ratio, reason)
            - allowed:    是否允许开新仓
            - risk_ratio: 有效单笔风险比例（占净值）
            - reason:     状态说明字符串
        """
        if risk_state.monthly_pnl_ratio <= -MONTHLY_CIRCUIT:
            return False, 0.0, "ACCOUNT_HALTED"
        if risk_state.weekly_pnl_ratio <= -WEEKLY_CIRCUIT:
            return False, 0.0, "STRATEGY_HALTED"
        if risk_state.consecutive_losses >= ALERT_LOSS_COUNT:
            return False, 0.0, "ALERT_HALTED"
        if risk_state.consecutive_losses >= PAUSE_LOSS_COUNT:
            return False, 0.0, "CONSECUTIVE_PAUSED"
        if risk_state.consecutive_losses >= REDUCE_LOSS_COUNT:
            return True, RISK_RATIO_REDUCED, "RISK_REDUCED"
        return True, RISK_RATIO_NORMAL, "NORMAL"
```

- [ ] **Step 4：运行 check 测试，确认全部通过**

```bash
source venv/bin/activate && pytest tests/risk/test_circuit.py -v
```

Expected: 所有 `test_check_*` 和 `test_imports` 通过

- [ ] **Step 5：提交**

```bash
git add risk/circuit.py tests/risk/test_circuit.py
git commit -m "feat(risk): CircuitBreaker.check() 熔断检查"
```

---

### Task 3：CircuitBreaker.update()

**Files:**
- Modify: `risk/circuit.py`（追加 update 静态方法）
- Modify: `tests/risk/test_circuit.py`（追加 update 测试）

- [ ] **Step 1：在 `test_circuit.py` 末尾追加 update 测试**

```python
# 在 test_circuit.py 末尾追加以下内容

# ── update() 测试 ──────────────────────────────────────────

def test_update_profit_clears_consecutive():
    """盈利（> 0）后，连续亏损计数清零，pnl 正常累加。"""
    old = RiskState(weekly_pnl_ratio=-0.02, monthly_pnl_ratio=-0.03, consecutive_losses=3)
    new = CircuitBreaker.update(old, trade_pnl_ratio=0.005)
    assert new.consecutive_losses == 0
    assert new.weekly_pnl_ratio == pytest.approx(-0.02 + 0.005)
    assert new.monthly_pnl_ratio == pytest.approx(-0.03 + 0.005)


def test_update_loss_increments_consecutive():
    """亏损（< 0）后，连续亏损计数递增。"""
    old = RiskState(consecutive_losses=2)
    new = CircuitBreaker.update(old, trade_pnl_ratio=-0.01)
    assert new.consecutive_losses == 3


def test_update_breakeven_increments_consecutive():
    """保本（== 0.0）计入亏损，连续亏损计数递增。"""
    old = RiskState(consecutive_losses=1)
    new = CircuitBreaker.update(old, trade_pnl_ratio=0.0)
    assert new.consecutive_losses == 2


def test_update_week_reset():
    """week_reset=True：weekly_pnl_ratio 从 0 开始累加，monthly 正常累加。"""
    old = RiskState(weekly_pnl_ratio=-0.04, monthly_pnl_ratio=-0.03, consecutive_losses=0)
    new = CircuitBreaker.update(old, trade_pnl_ratio=0.01, week_reset=True)
    assert new.weekly_pnl_ratio == pytest.approx(0.01)          # 清零后加 0.01
    assert new.monthly_pnl_ratio == pytest.approx(-0.03 + 0.01)  # 月值正常累加


def test_update_month_reset():
    """month_reset=True：monthly_pnl_ratio 从 0 开始累加，weekly 正常累加。"""
    old = RiskState(weekly_pnl_ratio=-0.02, monthly_pnl_ratio=-0.08, consecutive_losses=0)
    new = CircuitBreaker.update(old, trade_pnl_ratio=-0.01, month_reset=True)
    assert new.monthly_pnl_ratio == pytest.approx(-0.01)          # 清零后加 -0.01
    assert new.weekly_pnl_ratio == pytest.approx(-0.02 + (-0.01))  # 周值正常累加


def test_update_both_resets():
    """week_reset + month_reset 同时成立：两字段各自独立清零，互不影响。"""
    old = RiskState(weekly_pnl_ratio=-0.04, monthly_pnl_ratio=-0.09, consecutive_losses=1)
    new = CircuitBreaker.update(old, trade_pnl_ratio=-0.01, week_reset=True, month_reset=True)
    assert new.weekly_pnl_ratio == pytest.approx(-0.01)   # 独立清零后累加
    assert new.monthly_pnl_ratio == pytest.approx(-0.01)  # 独立清零后累加
    assert new.consecutive_losses == 2                     # 亏损，计数递增
```

- [ ] **Step 2：运行确认 update 测试失败（方法尚未实现）**

```bash
source venv/bin/activate && pytest tests/risk/test_circuit.py -v -k "update"
```

Expected: `AttributeError` 或 `FAILED`

- [ ] **Step 3：在 `risk/circuit.py` 的 CircuitBreaker 类中追加 update 静态方法**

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
            trade_pnl_ratio: 本次交易盈亏 / 净值（正为盈，负为亏，0 计入亏损）
            week_reset:      True 表示新的一周开始，weekly_pnl_ratio 先清零
            month_reset:     True 表示新的一月开始，monthly_pnl_ratio 先清零
                             两个字段独立处理，月初第一个交易日恰为周一时两者同时重置。
        """
        # 确定各字段起始值（week_reset / month_reset 独立处理，互不影响）
        weekly = 0.0 if week_reset else risk_state.weekly_pnl_ratio
        monthly = 0.0 if month_reset else risk_state.monthly_pnl_ratio

        # 累加本次交易盈亏
        weekly += trade_pnl_ratio
        monthly += trade_pnl_ratio

        # 更新连续亏损计数：严格 > 0 才清零，== 0 视为亏损
        if trade_pnl_ratio > 0:
            consecutive = 0
        else:
            consecutive = risk_state.consecutive_losses + 1

        return RiskState(
            weekly_pnl_ratio=weekly,
            monthly_pnl_ratio=monthly,
            consecutive_losses=consecutive,
        )
```

- [ ] **Step 4：运行全部 circuit 测试，确认全部通过**

```bash
source venv/bin/activate && pytest tests/risk/test_circuit.py -v
```

Expected: 所有测试通过（`test_imports` + 8 个 `check` + 6 个 `update`）

- [ ] **Step 5：提交**

```bash
git add risk/circuit.py tests/risk/test_circuit.py
git commit -m "feat(risk): CircuitBreaker.update() 风控状态更新"
```

---

### Task 4：PositionSizer.compute()

**Files:**
- Create: `risk/position.py`
- Create: `tests/risk/test_position.py`

- [ ] **Step 1：创建 `tests/risk/test_position.py`，写测试辅助函数 + 所有 compute 测试**

```python
# tests/risk/test_position.py
import pytest
from datetime import date

from signals import SignalResult
from risk import Position, Portfolio, SizedOrder
from risk.position import PositionSizer


# ── 测试辅助函数 ────────────────────────────────────────────

def make_signal(code: str, signal_type: str = "A", score: float = 0.8) -> SignalResult:
    return SignalResult(
        code=code,
        signal_type=signal_type,
        score=score,
        query_date=date(2024, 1, 15),
    )


def make_position(
    code: str,
    current_price: float = 100.0,
    quantity: int = 1000,
    signal_type: str = "A",
) -> Position:
    return Position(
        code=code,
        cost_price=current_price,   # 测试中成本价 = 当前价（简化）
        current_price=current_price,
        quantity=quantity,
        days_held=1,
        signal_type=signal_type,
    )


def make_portfolio(
    net_value: float = 1_000_000.0,
    positions: list = None,
) -> Portfolio:
    return Portfolio(net_value=net_value, positions=positions or [])


@pytest.fixture
def sizer():
    return PositionSizer()


# ── compute() 测试 ─────────────────────────────────────────

def test_compute_not_allowed(sizer):
    """allowed=False → 直接返回空列表，不计算仓位。"""
    signals = [make_signal("000001.XSHE")]
    portfolio = make_portfolio()
    result = sizer.compute(signals, portfolio, "NORMAL", allowed=False, risk_ratio=0.010)
    assert result == []


def test_compute_paused_regime(sizer):
    """market_regime=PAUSED → 不开新仓，返回空列表。"""
    signals = [make_signal("000001.XSHE")]
    portfolio = make_portfolio()
    result = sizer.compute(signals, portfolio, "PAUSED", allowed=True, risk_ratio=0.010)
    assert result == []


def test_compute_max_positions_reached(sizer):
    """当前持仓数已达 MAX_POSITIONS(5) → 返回空列表。"""
    positions = [
        make_position(f"00000{i}.XSHE", current_price=100.0, quantity=200)
        for i in range(1, 6)
    ]
    portfolio = make_portfolio(net_value=1_000_000, positions=positions)
    signals = [make_signal("000099.XSHE")]
    result = sizer.compute(signals, portfolio, "NORMAL", allowed=True, risk_ratio=0.010)
    assert result == []


def test_compute_insufficient_capital(sizer):
    """可用资金 < MIN_ORDER_SIZE(10000) → 返回空列表。"""
    # net_value=100_000, NORMAL上限70%=70_000
    # 已持仓市值=65_000 → 可用=5_000 < 10_000
    positions = [make_position("000001.XSHE", current_price=100.0, quantity=650)]
    portfolio = make_portfolio(net_value=100_000, positions=positions)
    signals = [make_signal("000002.XSHE")]
    result = sizer.compute(signals, portfolio, "NORMAL", allowed=True, risk_ratio=0.010)
    assert result == []


def test_compute_normal_single_signal(sizer):
    """NORMAL 状态，单信号正常开仓，三重约束取最小值。"""
    # net_value=1_000_000, 2只已持仓各20万市值 → 已用40万
    positions = [
        make_position("000001.XSHE", current_price=100.0, quantity=2000),  # 市值20万
        make_position("000002.XSHE", current_price=100.0, quantity=2000),  # 市值20万
    ]
    portfolio = make_portfolio(net_value=1_000_000, positions=positions)
    signals = [make_signal("000003.XSHE", score=0.9)]
    result = sizer.compute(signals, portfolio, "NORMAL", allowed=True, risk_ratio=0.010)

    assert len(result) == 1
    order = result[0]
    assert order.code == "000003.XSHE"
    # 理论仓位：1_000_000 × 1% ÷ 3% = 333_333
    # 单笔上限：1_000_000 × 20% = 200_000
    # 可用资金：700_000 - 400_000 = 300_000
    # 实际：min(333_333, 200_000, 300_000) = 200_000
    assert order.size_yuan == pytest.approx(200_000, rel=1e-6)


def test_compute_reduced_regime(sizer):
    """REDUCED 状态，总仓位上限为净值 35%（约 350_000）。"""
    portfolio = make_portfolio(net_value=1_000_000)  # 空仓
    signals = [make_signal("000001.XSHE", score=0.9)]
    result = sizer.compute(signals, portfolio, "REDUCED", allowed=True, risk_ratio=0.010)

    assert len(result) == 1
    # 理论：333_333；单笔上限：200_000；可用：350_000
    # 实际：min(333_333, 200_000, 350_000) = 200_000
    assert result[0].size_yuan == pytest.approx(200_000, rel=1e-6)


def test_compute_multi_signal_sorted_by_score(sizer):
    """多信号按 score 降序分配，高分信号优先获得仓位。"""
    portfolio = make_portfolio(net_value=1_000_000)  # 空仓
    signals = [
        make_signal("000001.XSHE", score=0.5),
        make_signal("000002.XSHE", score=0.9),  # 最高分
        make_signal("000003.XSHE", score=0.7),
    ]
    result = sizer.compute(signals, portfolio, "NORMAL", allowed=True, risk_ratio=0.010)

    assert len(result) == 3
    assert result[0].code == "000002.XSHE"  # 最高分排第一
    assert result[1].code == "000003.XSHE"
    assert result[2].code == "000001.XSHE"


def test_compute_risk_reduced_ratio(sizer):
    """连续亏损 ≥3 次（risk_ratio=0.005），理论仓位约为正常的一半。"""
    portfolio = make_portfolio(net_value=1_000_000)  # 空仓
    signals = [make_signal("000001.XSHE")]
    result = sizer.compute(signals, portfolio, "NORMAL", allowed=True, risk_ratio=0.005)

    assert len(result) == 1
    # 理论仓位：1_000_000 × 0.5% ÷ 3% ≈ 166_667
    # 单笔上限：200_000；可用：700_000
    # 实际：166_667
    assert result[0].size_yuan == pytest.approx(1_000_000 * 0.005 / 0.03, rel=1e-6)


def test_compute_single_position_cap(sizer):
    """单笔上限 20% 约束生效（理论仓位 > 20%，可用资金充足）。"""
    portfolio = make_portfolio(net_value=1_000_000)  # 空仓
    signals = [make_signal("000001.XSHE")]
    result = sizer.compute(signals, portfolio, "NORMAL", allowed=True, risk_ratio=0.010)

    assert len(result) == 1
    # 理论=333_333 > 单笔上限=200_000，约束生效
    assert result[0].size_yuan == pytest.approx(200_000, rel=1e-6)


def test_compute_available_capital_cap(sizer):
    """可用资金约束生效（已持仓较多，可用资金 < 理论仓位 < 单笔上限）。"""
    # net_value=1_000_000, 4只各16万市值=64万 → 可用=700_000-640_000=60_000
    positions = [
        make_position(f"00000{i}.XSHE", current_price=100.0, quantity=1600)
        for i in range(1, 5)
    ]
    portfolio = make_portfolio(net_value=1_000_000, positions=positions)
    signals = [make_signal("000099.XSHE")]
    result = sizer.compute(signals, portfolio, "NORMAL", allowed=True, risk_ratio=0.010)

    assert len(result) == 1
    # 三者大小：60_000(可用) < 200_000(单笔上限) < 333_333(理论)，可用资金最小，约束生效
    assert result[0].size_yuan == pytest.approx(60_000, rel=1e-6)


def test_compute_fills_to_max_positions(sizer):
    """已持仓4只时，最多再开1只新仓，后续信号均被丢弃。"""
    # 4只已持仓，每只1000元市值（极小，不影响可用资金）
    positions = [
        make_position(f"00000{i}.XSHE", current_price=10.0, quantity=100)
        for i in range(1, 5)
    ]
    portfolio = make_portfolio(net_value=1_000_000, positions=positions)
    # 6个信号，只能开1只（持仓数 4+1=5 即满 MAX_POSITIONS）
    signals = [make_signal(f"0000{90 + i}.XSHE", score=0.9 - i * 0.1) for i in range(6)]
    result = sizer.compute(signals, portfolio, "NORMAL", allowed=True, risk_ratio=0.010)

    assert len(result) == 1
    assert result[0].code == "000090.XSHE"  # 最高分（score=0.9）优先
```

- [ ] **Step 2：运行确认测试失败（PositionSizer 尚未实现）**

```bash
source venv/bin/activate && pytest tests/risk/test_position.py -v
```

Expected: `ImportError` 或 `ModuleNotFoundError`

- [ ] **Step 3：创建 `risk/position.py`，实现 PositionSizer.compute()**

```python
# risk/position.py
from typing import List

from signals import SignalResult
from risk import Portfolio, SizedOrder

# 仓位参数常量
MAX_POSITIONS = 5                  # 最大同时持仓数
POSITION_LIMIT_NORMAL = 0.70       # NORMAL 状态总仓位上限（占净值）
POSITION_LIMIT_REDUCED = 0.35      # REDUCED 状态总仓位上限（占净值）
SINGLE_POSITION_MAX = 0.20         # 单笔仓位上限（占净值）
STOP_LOSS_RATIO = 0.03             # 止损幅度（用于理论仓位计算：净值×风险比÷止损幅）
MIN_ORDER_SIZE = 10_000            # 最小开仓金额（元），低于此直接跳过


class PositionSizer:
    """
    仓位计算器：无状态，给信号列表计算实际仓位，返回带仓位的订单列表。
    调用方须先通过 CircuitBreaker.check() 获得 allowed 和 risk_ratio 再调用本方法。
    """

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
            portfolio:     当前持仓与净值（Position.current_price 须由 M5 填入）
            market_regime: "NORMAL" / "REDUCED" / "PAUSED"
            allowed:       CircuitBreaker.check() 返回的 allowed
            risk_ratio:    CircuitBreaker.check() 返回的 risk_ratio

        Returns:
            按 score 降序排列的 SizedOrder 列表（仅包含实际可开仓的信号）
        """
        if not allowed:
            return []

        if market_regime == "PAUSED":
            return []

        net_value = portfolio.net_value
        pos_count = len(portfolio.positions)

        if pos_count >= MAX_POSITIONS:
            return []

        # 确定总仓位上限
        if market_regime == "NORMAL":
            position_limit = net_value * POSITION_LIMIT_NORMAL
        else:  # REDUCED
            position_limit = net_value * POSITION_LIMIT_REDUCED

        # 当前持仓市值（使用当日收盘价）
        holding_value = sum(p.current_price * p.quantity for p in portfolio.positions)
        available = position_limit - holding_value

        if available <= 0:
            return []

        # 按 score 降序排列信号
        sorted_signals = sorted(signals, key=lambda s: s.score, reverse=True)

        # 理论仓位与单笔上限（在循环外计算，每笔信号相同）
        theoretical = net_value * risk_ratio / STOP_LOSS_RATIO
        single_cap = net_value * SINGLE_POSITION_MAX

        orders: List[SizedOrder] = []

        for signal in sorted_signals:
            if pos_count >= MAX_POSITIONS:
                break

            size = min(theoretical, single_cap, available)

            if size < MIN_ORDER_SIZE:
                break  # 可用资金不足，后续信号同样不足

            orders.append(SizedOrder(
                code=signal.code,
                signal_type=signal.signal_type,
                score=signal.score,
                size_yuan=size,
            ))
            available -= size
            pos_count += 1

        return orders
```

- [ ] **Step 4：运行所有 position 测试，确认全部通过**

```bash
source venv/bin/activate && pytest tests/risk/test_position.py -v
```

Expected: `11 passed`

- [ ] **Step 5：提交**

```bash
git add risk/position.py tests/risk/test_position.py
git commit -m "feat(risk): PositionSizer.compute() 仓位计算"
```

---

### Task 5：最终验收

**Files:** 无新增

- [ ] **Step 1：运行所有 risk 模块测试，确认全部通过**

```bash
source venv/bin/activate && pytest tests/risk/ -v
```

Expected: 所有测试通过（circuit: ~15 个，position: ~11 个）

- [ ] **Step 2：运行完整测试套件，确认 M1/M2/M3a 未被破坏**

```bash
source venv/bin/activate && pytest --tb=short
```

Expected: 全部通过，含 M1（30个）+ M2（21个）+ M3a（33个）+ M4 新增

- [ ] **Step 3：检查 risk 模块覆盖率**

```bash
source venv/bin/activate && pytest tests/risk/ --cov=risk --cov-report=term-missing
```

Expected: 覆盖率 ≥ 90%

- [ ] **Step 4：提交最终验收**

```bash
git commit --allow-empty -m "test(risk): M4 风控层验收通过，覆盖率 ≥ 90%"
```
