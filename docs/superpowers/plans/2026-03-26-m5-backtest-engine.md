# M5 回测引擎 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 实现逐日驱动的历史回测引擎，整合 M1-M4 所有模块，产出交易记录、日净值曲线和统计指标。

**Architecture:** 分层 OOP，四个类各司其职：BacktestEngine（逐日主循环）、PortfolioState（现金/持仓状态机）、ExitTracker（分钟级出场模拟，无状态）、MetricsCalculator（统计指标，无状态）。引擎通过 Callable 参数注入 M1-M4 依赖，保持可测试性。

**Tech Stack:** Python 3.10+, pandas, numpy, pytest；复用已有 risk/__init__.py 数据类（SizedOrder、RiskState、Portfolio）及 risk/circuit.py、risk/position.py。

**Spec:** `docs/superpowers/specs/2026-03-26-m5-backtest-engine-design.md`

---

## 文件结构

| 文件 | 职责 |
|------|------|
| `backtest/__init__.py` | ExitEvent、OpenPosition、TradeRecord、BacktestResult 数据类 |
| `backtest/portfolio.py` | PortfolioState：现金/持仓状态机 |
| `backtest/exit_tracker.py` | ExitTracker：分钟级出场模拟（无状态） |
| `backtest/metrics.py` | MetricsCalculator：统计指标（无状态） |
| `backtest/engine.py` | BacktestEngine：逐日主循环 |
| `tests/backtest/__init__.py` | 测试包初始化 |
| `tests/backtest/conftest.py` | 共享 fixture（fake K线工厂函数） |
| `tests/backtest/test_portfolio.py` | PortfolioState 单元测试 |
| `tests/backtest/test_exit_tracker.py` | ExitTracker 单元测试 |
| `tests/backtest/test_metrics.py` | MetricsCalculator 单元测试 |
| `tests/backtest/test_engine.py` | BacktestEngine 集成测试 |
| `config/params.yaml` | 新增 `backtest` 节（成本率、初始资金）和 exit.volume_confirm_ratio |

---

## Task 1: 初始化目录 + 数据类 + params

**Files:**
- Create: `backtest/__init__.py`
- Create: `tests/backtest/__init__.py`
- Create: `tests/backtest/conftest.py`
- Modify: `config/params.yaml`

- [ ] **Step 1: 在 params.yaml 末尾追加 backtest 节和缺失的 exit 参数**

```yaml
# config/params.yaml 末尾追加：

exit:
  trailing_activation: 0.01
  trailing_stop_pct: 0.005
  ma5_period: 5
  volume_lookback: 5
  volume_confirm_ratio: 1.0   # 追踪止盈放量确认阈值（当前量 > 近N根均量 × 此值）

backtest:
  initial_cash: 1000000        # 初始资金（元）
  buy_cost_rate: 0.0013        # 买入成本：佣金0.03% + 滑点0.10%
  sell_cost_rate: 0.0023       # 卖出成本：佣金0.03% + 印花税0.10% + 滑点0.10%
```

注意：`params.yaml` 已有 `exit:` 节，需合并（检查是否重复）。若已存在同名 key，以新值覆盖；若整个 `exit:` 节已存在，追加缺失的两个 key 即可。

- [ ] **Step 2: 创建 backtest/__init__.py**

```python
# backtest/__init__.py
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, time
from typing import Dict, List

import pandas as pd


@dataclass
class ExitEvent:
    """ExitTracker.simulate_day() 返回的出场信号。"""
    exit_price: float
    exit_reason: str       # "stop_loss" / "trailing" / "hard_exit"
    exit_bar_time: time


@dataclass
class OpenPosition:
    """
    回测引擎内部持仓记录（比 M4 的 Position 含更多追踪止盈状态）。
    hold_days：买入当日=0，次日起算=1，以此类推。
    """
    code: str
    signal_type: str
    buy_date: date
    buy_price: float           # 含买入成本（actual_buy_price = raw × 1.0013）
    shares: int
    peak_price: float          # 历史最高价，engine 跨日维护
    trailing_activated: bool   # 追踪止盈是否已激活
    hold_days: int             # 持仓天数（买入当日=0）
    status: str                # "active" / "limit_down_pending"


@dataclass
class TradeRecord:
    """每笔已完成交易记录。"""
    code: str
    signal_type: str
    buy_date: date
    buy_price: float           # 含买入成本
    sell_date: date
    sell_price: float          # 含卖出成本（已扣除）
    exit_reason: str           # "trailing"/"stop_loss"/"hard_exit"/"limit_down_exit"
    pnl_ratio: float           # (sell_price - buy_price) / buy_price


@dataclass
class BacktestResult:
    """回测引擎最终输出。"""
    trades: List[TradeRecord]
    daily_nav: pd.Series       # index=date, value=净值比（初始=1.0）
    metrics: Dict[str, float]  # overall 指标
    by_signal: Dict[str, Dict[str, float]]  # 按信号类型分组指标
```

- [ ] **Step 3: 创建测试目录和 conftest.py**

```python
# tests/backtest/__init__.py
# 空文件
```

```python
# tests/backtest/conftest.py
"""
共享 fixture 和 K线构造工具，供 ExitTracker / PortfolioState 测试使用。
"""
from __future__ import annotations

import datetime as dt
from datetime import date
from typing import List, Optional

import pandas as pd
import numpy as np
import pytest

from backtest import OpenPosition
from risk import SizedOrder


def make_exit_min1_bars(
    code: str,
    query_date: date,
    closes: Optional[List[float]] = None,
    volumes: Optional[List[float]] = None,
    highs: Optional[List[float]] = None,
) -> pd.DataFrame:
    """
    构造 ExitTracker 测试用的1分钟K线（09:30~14:55，共236根）。
    上午：09:30~11:29 = 120根；下午：13:00~14:55 = 116根。
    默认 close=100.0，volume=1000，high=close+0.5。
    """
    # 上午 09:30-11:29（最后一根 bar 开始于 11:29，覆盖 11:29~11:30 收盘）
    times_am = (
        [dt.time(9, m) for m in range(30, 60)]    # 30根
        + [dt.time(10, m) for m in range(0, 60)]  # 60根
        + [dt.time(11, m) for m in range(0, 30)]  # 30根
    )
    # 下午 13:00-14:55（含14:55兜底清仓 bar）
    times_pm = (
        [dt.time(13, m) for m in range(0, 60)]    # 60根
        + [dt.time(14, m) for m in range(0, 56)]  # 56根（14:00-14:55）
    )
    all_times = times_am + times_pm
    timestamps = [dt.datetime.combine(query_date, t) for t in all_times]

    n = len(timestamps)
    if closes is None:
        closes = [100.0] * n
    if volumes is None:
        volumes = [1000.0] * n
    if highs is None:
        highs = [c + 0.5 for c in closes]

    df = pd.DataFrame({
        "code": code,
        "open": closes,
        "high": highs,
        "low": [c - 0.5 for c in closes],
        "close": closes,
        "volume": volumes,
        "money": [c * v for c, v in zip(closes, volumes)],
    }, index=pd.DatetimeIndex(timestamps))
    return df


def make_exit_min5_bars(
    code: str,
    query_date: date,
    closes: Optional[List[float]] = None,
    opens: Optional[List[float]] = None,
) -> pd.DataFrame:
    """
    构造 ExitTracker 测试用的5分钟K线（09:30~14:55，共48根）。
    上午：09:30~11:25 = 24根；下午：13:00~14:55 = 24根。
    """
    times_am = (
        [dt.time(9, m) for m in range(30, 60, 5)]   # 6根
        + [dt.time(10, m) for m in range(0, 60, 5)] # 12根
        + [dt.time(11, m) for m in range(0, 30, 5)] # 6根（11:00/05/10/15/20/25）
    )
    times_pm = (
        [dt.time(13, m) for m in range(0, 60, 5)]   # 12根
        + [dt.time(14, m) for m in range(0, 56, 5)] # 12根（14:00/05/.../14:55）
    )
    all_times = times_am + times_pm
    timestamps = [dt.datetime.combine(query_date, t) for t in all_times]

    n = len(timestamps)
    if closes is None:
        closes = [100.0] * n
    if opens is None:
        opens = closes[:]

    df = pd.DataFrame({
        "code": code,
        "open": opens,
        "high": [c + 0.5 for c in closes],
        "low": [c - 0.5 for c in closes],
        "close": closes,
        "volume": [2000.0] * n,
        "money": [c * 2000 for c in closes],
    }, index=pd.DatetimeIndex(timestamps))
    return df


def make_open_position(
    code: str = "000001.XSHE",
    buy_price: float = 100.0,
    hold_days: int = 1,
    peak_price: Optional[float] = None,
    trailing_activated: bool = False,
    signal_type: str = "A",
) -> OpenPosition:
    """构造测试用 OpenPosition。"""
    return OpenPosition(
        code=code,
        signal_type=signal_type,
        buy_date=date(2025, 1, 1),
        buy_price=buy_price,
        shares=1000,
        peak_price=peak_price if peak_price is not None else buy_price,
        trailing_activated=trailing_activated,
        hold_days=hold_days,
        status="active",
    )


@pytest.fixture
def sample_params():
    """最小化 params 供 ExitTracker / Engine 测试使用。"""
    return {
        "risk": {
            "stop_loss_pct": 0.03,
            "max_holding_days": 3,
        },
        "exit": {
            "trailing_activation": 0.01,
            "trailing_stop_pct": 0.005,
            "volume_lookback": 5,
            "volume_confirm_ratio": 1.0,
        },
        "backtest": {
            "initial_cash": 1_000_000,
            "buy_cost_rate": 0.0013,
            "sell_cost_rate": 0.0023,
        },
    }


def make_sized_order(
    code: str = "000001.XSHE",
    signal_type: str = "A",
    size_yuan: float = 100_000,
) -> SizedOrder:
    return SizedOrder(code=code, signal_type=signal_type, score=0.8, size_yuan=size_yuan)
```

- [ ] **Step 4: 写冒烟测试，验证数据类可实例化**

```python
# tests/backtest/test_portfolio.py — 先写冒烟测试（后续补充真正的单元测试）
from datetime import date, time
from backtest import ExitEvent, OpenPosition, TradeRecord, BacktestResult
import pandas as pd


def test_dataclasses_instantiate():
    evt = ExitEvent(exit_price=97.0, exit_reason="stop_loss", exit_bar_time=time(10, 30))
    assert evt.exit_reason == "stop_loss"

    pos = OpenPosition(
        code="000001.XSHE", signal_type="A",
        buy_date=date(2025, 1, 2), buy_price=100.13,
        shares=1000, peak_price=102.0,
        trailing_activated=False, hold_days=1, status="active",
    )
    assert pos.hold_days == 1

    trade = TradeRecord(
        code="000001.XSHE", signal_type="A",
        buy_date=date(2025, 1, 2), buy_price=100.13,
        sell_date=date(2025, 1, 3), sell_price=103.0,
        exit_reason="trailing", pnl_ratio=0.028,
    )
    assert trade.pnl_ratio == pytest.approx(0.028)

    result = BacktestResult(
        trades=[trade],
        daily_nav=pd.Series({date(2025, 1, 2): 1.0}),
        metrics={"win_rate": 1.0},
        by_signal={"A": {"win_rate": 1.0}},
    )
    assert len(result.trades) == 1
```

注意：test_portfolio.py 顶部需要 `import pytest`。

- [ ] **Step 5: 运行冒烟测试**

```bash
cd ~/PycharmProjects/quant-a-shares && source bin/activate
pytest tests/backtest/test_portfolio.py -v
```

Expected: PASS（1 test）

- [ ] **Step 6: Commit**

```bash
git add backtest/__init__.py tests/backtest/__init__.py tests/backtest/conftest.py tests/backtest/test_portfolio.py config/params.yaml
git commit -m "feat: 初始化 backtest 模块目录和核心数据类"
```

---

## Task 2: PortfolioState

**Files:**
- Create: `backtest/portfolio.py`
- Modify: `tests/backtest/test_portfolio.py`

- [ ] **Step 1: 写 PortfolioState 单元测试（TDD）**

将 `tests/backtest/test_portfolio.py` 中的冒烟测试保留，追加以下测试类：

```python
# tests/backtest/test_portfolio.py（在现有 import 基础上追加）
import pytest
from datetime import date, time
from backtest import ExitEvent, OpenPosition, TradeRecord, BacktestResult
from backtest.portfolio import PortfolioState
from tests.backtest.conftest import make_sized_order


class TestPortfolioState:

    def test_open_position_deducts_cash(self):
        """开仓后现金减少，持仓正确。"""
        p = PortfolioState(initial_cash=1_000_000)
        order = make_sized_order(code="000001.XSHE", size_yuan=100_000)
        pos = p.open_position(order, buy_price_raw=100.0, buy_cost_rate=0.0013, buy_date=date(2025, 1, 2))

        # actual_price = 100.0 * 1.0013 = 100.13
        # shares = int(100_000 / 100.13 / 100) * 100 = 900
        assert pos.shares == 900
        assert pos.buy_price == pytest.approx(100.13)
        assert p.cash == pytest.approx(1_000_000 - 100.13 * 900)
        assert "000001.XSHE" in p.positions

    def test_close_position_returns_cash(self):
        """平仓后持仓清除，现金回收。"""
        p = PortfolioState(initial_cash=1_000_000)
        order = make_sized_order(code="000001.XSHE", size_yuan=100_000)
        p.open_position(order, 100.0, 0.0013, date(2025, 1, 2))
        cash_before = p.cash

        record = p.close_position("000001.XSHE", 103.0, 0.0023, date(2025, 1, 3), "trailing")

        assert "000001.XSHE" not in p.positions
        # actual_sell = 103.0 * (1 - 0.0023) = 102.7631
        assert record.sell_price == pytest.approx(103.0 * 0.9977, rel=1e-4)
        assert p.cash > cash_before  # 盈利后现金增加

    def test_nav_includes_unrealized_pnl(self):
        """nav() 含未实现盈亏，用传入的 current_prices。"""
        p = PortfolioState(initial_cash=1_000_000)
        order = make_sized_order(code="000001.XSHE", size_yuan=100_000)
        p.open_position(order, 100.0, 0.0013, date(2025, 1, 2))
        nav = p.nav({"000001.XSHE": 110.0})
        # 900 股 × 110.0 + 剩余现金
        expected = p.cash + 900 * 110.0
        assert nav == pytest.approx(expected)

    def test_increment_hold_days(self):
        """increment_hold_days 正确递增。"""
        p = PortfolioState(initial_cash=1_000_000)
        order = make_sized_order(code="000001.XSHE", size_yuan=100_000)
        p.open_position(order, 100.0, 0.0013, date(2025, 1, 2))
        assert p.positions["000001.XSHE"].hold_days == 0
        p.increment_hold_days("000001.XSHE")
        assert p.positions["000001.XSHE"].hold_days == 1

    def test_update_position_state(self):
        """update_position_state 更新追踪状态和跌停标记。"""
        p = PortfolioState(initial_cash=1_000_000)
        order = make_sized_order(code="000001.XSHE", size_yuan=100_000)
        p.open_position(order, 100.0, 0.0013, date(2025, 1, 2))
        p.update_position_state("000001.XSHE", peak_price=105.0, trailing_activated=True, status="limit_down_pending")
        pos = p.positions["000001.XSHE"]
        assert pos.peak_price == 105.0
        assert pos.trailing_activated is True
        assert pos.status == "limit_down_pending"
```

- [ ] **Step 2: 运行测试，确认全部 FAIL**

```bash
pytest tests/backtest/test_portfolio.py::TestPortfolioState -v
```

Expected: 5 tests FAIL with ImportError or AttributeError

- [ ] **Step 3: 实现 backtest/portfolio.py**

```python
# backtest/portfolio.py
from __future__ import annotations

from datetime import date
from typing import Dict

from backtest import OpenPosition, TradeRecord
from risk import SizedOrder


class PortfolioState:
    """
    账户状态机：管理现金和持仓，无出场/信号逻辑。
    所有传入价格均为 raw price（未含成本），成本率在此处嵌入。
    """

    def __init__(self, initial_cash: float) -> None:
        self._cash: float = initial_cash
        self._positions: Dict[str, OpenPosition] = {}

    @property
    def cash(self) -> float:
        return self._cash

    @property
    def positions(self) -> Dict[str, OpenPosition]:
        return self._positions

    def open_position(
        self,
        order: SizedOrder,
        buy_price_raw: float,
        buy_cost_rate: float,
        buy_date: date,
    ) -> OpenPosition:
        """
        建仓。actual_buy_price = buy_price_raw × (1 + buy_cost_rate)。
        股数按整手（100股）向下取整，扣除对应现金。
        """
        actual_price = buy_price_raw * (1 + buy_cost_rate)
        shares = int(order.size_yuan / actual_price / 100) * 100
        if shares <= 0:
            raise ValueError(
                f"仓位太小，无法建仓: code={order.code}, size_yuan={order.size_yuan}, "
                f"price={actual_price:.2f}"
            )
        self._cash -= actual_price * shares
        pos = OpenPosition(
            code=order.code,
            signal_type=order.signal_type,
            buy_date=buy_date,
            buy_price=actual_price,
            shares=shares,
            peak_price=actual_price,
            trailing_activated=False,
            hold_days=0,
            status="active",
        )
        self._positions[order.code] = pos
        return pos

    def close_position(
        self,
        code: str,
        sell_price_raw: float,
        sell_cost_rate: float,
        sell_date: date,
        exit_reason: str,
    ) -> TradeRecord:
        """
        平仓。actual_sell_price = sell_price_raw × (1 - sell_cost_rate)。
        回收现金，返回 TradeRecord。
        """
        pos = self._positions.pop(code)
        actual_sell = sell_price_raw * (1 - sell_cost_rate)
        self._cash += actual_sell * pos.shares
        pnl = (actual_sell - pos.buy_price) / pos.buy_price
        return TradeRecord(
            code=code,
            signal_type=pos.signal_type,
            buy_date=pos.buy_date,
            buy_price=pos.buy_price,
            sell_date=sell_date,
            sell_price=actual_sell,
            exit_reason=exit_reason,
            pnl_ratio=pnl,
        )

    def increment_hold_days(self, code: str) -> None:
        """每日主循环步骤2（simulate_day 前）递增持仓天数。"""
        self._positions[code].hold_days += 1

    def update_position_state(
        self,
        code: str,
        peak_price: float,
        trailing_activated: bool,
        status: str,
    ) -> None:
        """每日主循环步骤5结束后，更新追踪止盈状态和跌停标记（不含 hold_days）。"""
        pos = self._positions[code]
        pos.peak_price = peak_price
        pos.trailing_activated = trailing_activated
        pos.status = status

    def nav(self, current_prices: Dict[str, float]) -> float:
        """当前净值 = 现金 + Σ(持仓数 × 当前价格)。"""
        holdings = sum(
            pos.shares * current_prices.get(pos.code, pos.buy_price)
            for pos in self._positions.values()
        )
        return self._cash + holdings
```

- [ ] **Step 4: 运行测试，确认全部 PASS**

```bash
pytest tests/backtest/test_portfolio.py -v
```

Expected: 6 tests PASS（含冒烟测试）

- [ ] **Step 5: Commit**

```bash
git add backtest/portfolio.py tests/backtest/test_portfolio.py
git commit -m "feat: 实现 PortfolioState，通过5项单元测试"
```

---

## Task 3: ExitTracker — 基础出场逻辑

**Files:**
- Create: `backtest/exit_tracker.py`
- Create: `tests/backtest/test_exit_tracker.py`

- [ ] **Step 1: 写 ExitTracker 基础场景测试**

```python
# tests/backtest/test_exit_tracker.py
from __future__ import annotations

import datetime as dt
import pytest
from datetime import date

from backtest import ExitEvent, OpenPosition
from backtest.exit_tracker import ExitTracker
from tests.backtest.conftest import make_exit_min1_bars, make_exit_min5_bars, make_open_position


QUERY_DATE = date(2025, 3, 1)


class TestExitTrackerBasic:
    """止损、兜底清仓、激活线、peak_price 更新。"""

    def test_stop_loss_triggers(self, sample_params):
        """close 跌破 buy_price × 0.97 时，返回 stop_loss ExitEvent。"""
        buy_price = 100.0
        # 构造所有 bar close 均为 97.0（触发止损）
        closes = [97.0] * 236
        min1 = make_exit_min1_bars("000001.XSHE", QUERY_DATE, closes=closes)
        min5 = make_exit_min5_bars("000001.XSHE", QUERY_DATE)
        pos = make_open_position(buy_price=buy_price, hold_days=1)

        tracker = ExitTracker()
        event, _, _ = tracker.simulate_day(pos, min1, min5, sample_params)

        assert event is not None
        assert event.exit_reason == "stop_loss"
        assert event.exit_price == pytest.approx(97.0)

    def test_hard_exit_at_day3_1455(self, sample_params):
        """hold_days=3 时，14:55 触发兜底清仓。"""
        closes = [100.0] * 236  # 未触发止损，未激活追踪
        min1 = make_exit_min1_bars("000001.XSHE", QUERY_DATE, closes=closes)
        min5 = make_exit_min5_bars("000001.XSHE", QUERY_DATE)
        pos = make_open_position(buy_price=100.0, hold_days=3)

        tracker = ExitTracker()
        event, _, _ = tracker.simulate_day(pos, min1, min5, sample_params)

        assert event is not None
        assert event.exit_reason == "hard_exit"
        assert event.exit_bar_time == dt.time(14, 55)

    def test_hard_exit_priority_over_trailing(self, sample_params):
        """兜底清仓优先级高于追踪止盈：hold_days=3，追踪已激活且回撤，应返回 hard_exit。"""
        # close 先涨到 101.5（激活追踪），再回落到 100（触发追踪），最后在14:55=100
        n = 226
        closes = [100.0] * n
        # 让某根 bar 触发激活：index 10 涨到 101.5
        closes[10] = 101.5
        closes[11] = 100.0  # 回落，若追踪已激活可能触发，但 14:55 更高优先级
        min1 = make_exit_min1_bars("000001.XSHE", QUERY_DATE, closes=closes)
        min5 = make_exit_min5_bars("000001.XSHE", QUERY_DATE)
        pos = make_open_position(buy_price=100.0, hold_days=3, peak_price=101.5, trailing_activated=True)

        tracker = ExitTracker()
        event, _, _ = tracker.simulate_day(pos, min1, min5, sample_params)

        assert event is not None
        assert event.exit_reason == "hard_exit"

    def test_trailing_activation(self, sample_params):
        """close 达到 buy_price × 1.01 后，new_trailing_activated=True。"""
        closes = [101.0] * 236  # 全程 > 100×1.01
        min1 = make_exit_min1_bars("000001.XSHE", QUERY_DATE, closes=closes)
        min5 = make_exit_min5_bars("000001.XSHE", QUERY_DATE)
        pos = make_open_position(buy_price=100.0, hold_days=1, trailing_activated=False)

        tracker = ExitTracker()
        # 激活后未触发出场（回撤不足），应返回 None
        event, _, new_trailing = tracker.simulate_day(pos, min1, min5, sample_params)

        # trailing 应已激活
        assert new_trailing is True

    def test_peak_price_updated(self, sample_params):
        """peak_price 正确更新为历史最高。"""
        closes = [100.0, 102.0, 101.0] + [100.0] * 233
        highs = [c + 0.3 for c in closes]
        min1 = make_exit_min1_bars("000001.XSHE", QUERY_DATE, closes=closes, highs=highs)
        min5 = make_exit_min5_bars("000001.XSHE", QUERY_DATE)
        pos = make_open_position(buy_price=100.0, hold_days=1, peak_price=100.0)

        tracker = ExitTracker()
        _, new_peak, _ = tracker.simulate_day(pos, min1, min5, sample_params)

        assert new_peak == pytest.approx(102.3)  # max(highs) = 102.0 + 0.3

    def test_no_exit_when_conditions_not_met(self, sample_params):
        """正常持仓，无触发条件时返回 None。"""
        closes = [100.5] * 236
        min1 = make_exit_min1_bars("000001.XSHE", QUERY_DATE, closes=closes)
        min5 = make_exit_min5_bars("000001.XSHE", QUERY_DATE)
        pos = make_open_position(buy_price=100.0, hold_days=1)

        tracker = ExitTracker()
        event, _, _ = tracker.simulate_day(pos, min1, min5, sample_params)

        assert event is None
```

- [ ] **Step 2: 运行测试，确认全部 FAIL**

```bash
pytest tests/backtest/test_exit_tracker.py -v
```

Expected: 6 tests FAIL with ImportError

- [ ] **Step 3: 实现 backtest/exit_tracker.py（基础逻辑，不含 _confirm_trailing_exit）**

```python
# backtest/exit_tracker.py
from __future__ import annotations

import datetime as dt
from typing import Optional, Tuple

import numpy as np
import pandas as pd

from backtest import ExitEvent, OpenPosition

TIME_HARD_EXIT = dt.time(14, 55)


class ExitTracker:
    """
    分钟级出场模拟器（无状态）。每日调用一次。

    出场优先级（高→低）：
    1. 兜底清仓：hold_days >= hard_exit_hold_days 且 bar_time == 14:55
    2. 止损：close <= buy_price × (1 - stop_loss_rate)
    3. 追踪止盈（激活后）：三条件同时满足
    """

    def simulate_day(
        self,
        position: OpenPosition,
        min1_bars: pd.DataFrame,
        min5_bars: pd.DataFrame,
        params: dict,
        is_limit_down: bool = False,
    ) -> Tuple[Optional[ExitEvent], float, bool]:
        """
        模拟当日出场逻辑。

        Returns:
            (ExitEvent 或 None, new_peak_price, new_trailing_activated)
            若返回 None 且 is_limit_down=True，engine 应设置 limit_down_pending。
        """
        stop_loss_rate = params["risk"]["stop_loss_pct"]
        trailing_activate_rate = params["exit"]["trailing_activation"]
        trailing_pullback_rate = params["exit"]["trailing_stop_pct"]
        hard_exit_days = params["risk"]["max_holding_days"]

        buy_price = position.buy_price
        peak_price = position.peak_price
        trailing_activated = position.trailing_activated

        for bar_index, (ts, bar) in enumerate(min1_bars.iterrows()):
            bar_time = ts.time()

            # 优先级1：兜底清仓
            if position.hold_days >= hard_exit_days and bar_time == TIME_HARD_EXIT:
                return (
                    ExitEvent(
                        exit_price=float(bar["close"]),
                        exit_reason="hard_exit",
                        exit_bar_time=bar_time,
                    ),
                    peak_price,
                    trailing_activated,
                )

            # 优先级2：止损
            if bar["close"] <= buy_price * (1 - stop_loss_rate):
                return (
                    ExitEvent(
                        exit_price=float(bar["close"]),
                        exit_reason="stop_loss",
                        exit_bar_time=bar_time,
                    ),
                    max(peak_price, float(bar["high"])),
                    trailing_activated,
                )

            # 更新 peak_price（止损未触发后才更新）
            peak_price = max(peak_price, float(bar["high"]))

            # 优先级3：追踪止盈出场（激活后）
            if trailing_activated:
                pullback = (peak_price - float(bar["close"])) / peak_price
                if pullback > trailing_pullback_rate:
                    if self._confirm_trailing_exit(bar, bar_index, min1_bars, min5_bars, params):
                        return (
                            ExitEvent(
                                exit_price=float(bar["close"]),
                                exit_reason="trailing",
                                exit_bar_time=bar_time,
                            ),
                            peak_price,
                            trailing_activated,
                        )

            # 追踪止盈激活线检查
            if not trailing_activated:
                if bar["close"] >= buy_price * (1 + trailing_activate_rate):
                    trailing_activated = True

        return None, peak_price, trailing_activated

    def _confirm_trailing_exit(
        self,
        bar: pd.Series,
        bar_index: int,
        min1_bars: pd.DataFrame,
        min5_bars: pd.DataFrame,
        params: dict,
    ) -> bool:
        """
        追踪止盈三条件确认（条件1已在调用方判断）：
        条件2：close < 最新已收盘5分钟K线的MA5
        条件3：当前1分钟量 > 近N根均量 × volume_confirm_ratio
        """
        volume_lookback = params["exit"].get("volume_lookback", 5)
        volume_confirm_ratio = params["exit"].get("volume_confirm_ratio", 1.0)
        bar_time = bar.name.time()

        # 条件2：close < MA5（取截至当前时刻的最新5分钟K线的MA5）
        relevant_5min = min5_bars[min5_bars.index.time <= bar_time]
        if relevant_5min.empty:
            return False
        n5 = len(relevant_5min)
        ma5 = float(relevant_5min["close"].iloc[max(0, n5 - 5):].mean())
        if float(bar["close"]) >= ma5:
            return False

        # 条件3：当前量 > 近N根均量 × confirm_ratio
        start_vol = max(0, bar_index - volume_lookback)
        recent_vols = min1_bars["volume"].iloc[start_vol:bar_index]
        if len(recent_vols) == 0:
            return True  # 无历史量，视为满足
        avg_vol = float(recent_vols.mean())
        if float(bar["volume"]) <= avg_vol * volume_confirm_ratio:
            return False

        return True
```

- [ ] **Step 4: 运行测试，确认全部 PASS**

```bash
pytest tests/backtest/test_exit_tracker.py::TestExitTrackerBasic -v
```

Expected: 6 tests PASS

- [ ] **Step 5: Commit**

```bash
git add backtest/exit_tracker.py tests/backtest/test_exit_tracker.py
git commit -m "feat: 实现 ExitTracker 基础出场逻辑（止损/兜底清仓/激活线），通过6项测试"
```

---

## Task 4: ExitTracker — 追踪止盈三条件

**Files:**
- Modify: `tests/backtest/test_exit_tracker.py`（追加测试类）

- [ ] **Step 1: 追加 _confirm_trailing_exit 测试**

在 `tests/backtest/test_exit_tracker.py` 末尾追加：

```python
class TestConfirmTrailingExit:
    """_confirm_trailing_exit 三条件测试。"""

    def _make_scenario(
        self,
        buy_price: float = 100.0,
        peak_price: float = 102.0,
        current_close: float = 101.4,
        current_volume: float = 2000.0,
        hist_volumes: Optional[List[float]] = None,
        min5_closes: Optional[List[float]] = None,
    ):
        """
        构造追踪止盈场景：peak=102，close=101.4，pullback=(102-101.4)/102=0.588% > 0.5%。
        默认5min bars 均值 > close，确保条件2满足。
        """
        from typing import Optional, List
        n1 = 226
        closes_1min = [100.0] * n1
        # 第10根bar涨到102.1（激活），最后一根=current_close
        closes_1min[10] = 102.1
        closes_1min[-1] = current_close

        volumes_1min = [1000.0] * n1
        if hist_volumes:
            for i, v in enumerate(hist_volumes[-5:]):
                volumes_1min[-(6 - i)] = v
        volumes_1min[-1] = current_volume

        min1 = make_exit_min1_bars("000001.XSHE", QUERY_DATE, closes=closes_1min, volumes=volumes_1min)

        n5 = 49
        if min5_closes is None:
            # MA5 = 103（高于 current_close=101.4），条件2满足
            min5_closes = [103.0] * n5
        min5 = make_exit_min5_bars("000001.XSHE", QUERY_DATE, closes=min5_closes)

        pos = make_open_position(
            buy_price=buy_price, hold_days=2,
            peak_price=peak_price, trailing_activated=True,
        )
        return min1, min5, pos

    def test_trailing_all_conditions_pass(self, sample_params):
        """三条件全满足时，触发追踪出场。"""
        min1, min5, pos = self._make_scenario(
            current_close=101.4,
            current_volume=2000.0,   # > 近5根均值1000 × 1.0 ✓
        )
        tracker = ExitTracker()
        event, _, _ = tracker.simulate_day(pos, min1, min5, sample_params)
        # 应出场（reason=trailing）
        assert event is not None
        assert event.exit_reason == "trailing"

    def test_trailing_fails_condition2_close_above_ma5(self, sample_params):
        """条件2不满足（close >= MA5）时，不触发追踪出场。"""
        # MA5 = 100.0（低于 close=101.4），条件2不满足
        min5_closes = [100.0] * 49
        min1, min5, pos = self._make_scenario(
            current_close=101.4,
            min5_closes=min5_closes,
        )
        tracker = ExitTracker()
        event, _, _ = tracker.simulate_day(pos, min1, min5, sample_params)
        # 追踪止盈不触发（close 高于 MA5）
        assert event is None or event.exit_reason != "trailing"

    def test_trailing_fails_condition3_low_volume(self, sample_params):
        """条件3不满足（当前量不放量）时，不触发追踪出场。"""
        min1, min5, pos = self._make_scenario(
            current_close=101.4,
            current_volume=500.0,    # < 近5根均值1000 × 1.0，不满足
        )
        tracker = ExitTracker()
        event, _, _ = tracker.simulate_day(pos, min1, min5, sample_params)
        assert event is None or event.exit_reason != "trailing"

    def test_stop_loss_still_triggers_when_trailing_activated(self, sample_params):
        """追踪止盈已激活后，止损仍然生效（极端行情）。"""
        closes = [100.0] * 236
        closes[10] = 101.5   # 激活追踪
        closes[20] = 97.0    # 跌破止损
        min1 = make_exit_min1_bars("000001.XSHE", QUERY_DATE, closes=closes)
        min5 = make_exit_min5_bars("000001.XSHE", QUERY_DATE)
        pos = make_open_position(buy_price=100.0, hold_days=1, trailing_activated=True, peak_price=101.5)

        tracker = ExitTracker()
        event, _, _ = tracker.simulate_day(pos, min1, min5, sample_params)

        assert event is not None
        assert event.exit_reason == "stop_loss"
```

文件顶部需要加 `from typing import Optional, List`（或在函数内局部导入）。

- [ ] **Step 2: 运行新增测试，确认全部 FAIL**

```bash
pytest tests/backtest/test_exit_tracker.py::TestConfirmTrailingExit -v
```

Expected: FAIL（_confirm_trailing_exit 尚未通过测试）

- [ ] **Step 3: 运行全部 ExitTracker 测试，确认旧测试仍 PASS**

```bash
pytest tests/backtest/test_exit_tracker.py -v
```

Expected: 6 旧测试 PASS，4 新测试结果待观察

- [ ] **Step 4: 如有失败，检查 make_exit_min1_bars 构造逻辑**

关键：`make_exit_min1_bars` 生成的 timestamps 需要包含 14:55（hard_exit）。验证：

```bash
python -c "
from tests.backtest.conftest import make_exit_min1_bars
from datetime import date
df = make_exit_min1_bars('000001.XSHE', date(2025,3,1))
print('总行数:', len(df))
print('最后5行时间:', df.index[-5:].time)
"
```

Expected: 总行数 226，最后时间包含 14:55。若不对，修复 conftest.py 中的时间戳生成逻辑。

- [ ] **Step 5: 运行全部 ExitTracker 测试**

```bash
pytest tests/backtest/test_exit_tracker.py -v
```

Expected: 10 tests PASS

- [ ] **Step 6: Commit**

```bash
git add tests/backtest/test_exit_tracker.py
git commit -m "test: 补充 ExitTracker 追踪止盈三条件测试，全部通过"
```

---

## Task 5: MetricsCalculator

**Files:**
- Create: `backtest/metrics.py`
- Create: `tests/backtest/test_metrics.py`

- [ ] **Step 1: 写测试**

```python
# tests/backtest/test_metrics.py
from __future__ import annotations

import datetime as dt
import math
from datetime import date

import numpy as np
import pandas as pd
import pytest

from backtest import TradeRecord
from backtest.metrics import MetricsCalculator


def make_trade(pnl: float, signal: str = "A") -> TradeRecord:
    return TradeRecord(
        code="000001.XSHE", signal_type=signal,
        buy_date=date(2025, 1, 2), buy_price=100.0,
        sell_date=date(2025, 1, 3), sell_price=100.0 * (1 + pnl),
        exit_reason="trailing", pnl_ratio=pnl,
    )


class TestMetricsCalculator:

    def test_all_wins(self):
        """全胜 → win_rate=1.0。"""
        trades = [make_trade(0.02), make_trade(0.03), make_trade(0.01)]
        nav = pd.Series({date(2025, 1, i): 1.0 + i * 0.01 for i in range(1, 11)})
        calc = MetricsCalculator()
        overall, _ = calc.compute(trades, nav)
        assert overall["win_rate"] == 1.0
        assert overall["trade_count"] == 3

    def test_all_losses(self):
        """全败 → win_rate=0.0。"""
        trades = [make_trade(-0.03), make_trade(-0.02)]
        nav = pd.Series({date(2025, 1, i): 1.0 - i * 0.01 for i in range(1, 6)})
        calc = MetricsCalculator()
        overall, _ = calc.compute(trades, nav)
        assert overall["win_rate"] == 0.0

    def test_max_drawdown_correct(self):
        """用已知净值序列验证最大回撤公式。"""
        # 净值：1.0→1.2→0.9→1.1，最大回撤 = (1.2-0.9)/1.2 = 0.25
        nav = pd.Series({
            date(2025, 1, 1): 1.0,
            date(2025, 1, 2): 1.2,
            date(2025, 1, 3): 0.9,
            date(2025, 1, 4): 1.1,
        })
        calc = MetricsCalculator()
        overall, _ = calc.compute([make_trade(0.01)], nav)
        assert overall["max_drawdown"] == pytest.approx(0.25, rel=1e-3)

    def test_by_signal_grouping(self):
        """by_signal 按信号类型正确分组。"""
        trades = [
            make_trade(0.02, "A"), make_trade(-0.01, "A"),
            make_trade(0.03, "B"),
        ]
        nav = pd.Series({date(2025, 1, i): 1.0 for i in range(1, 5)})
        calc = MetricsCalculator()
        _, by_signal = calc.compute(trades, nav)
        assert by_signal["A"]["trade_count"] == 2
        assert by_signal["A"]["win_rate"] == pytest.approx(0.5)
        assert by_signal["B"]["trade_count"] == 1
        assert by_signal["C"]["trade_count"] == 0

    def test_empty_trades(self):
        """无交易时返回零指标，不崩溃。"""
        nav = pd.Series({date(2025, 1, i): 1.0 for i in range(1, 5)})
        calc = MetricsCalculator()
        overall, _ = calc.compute([], nav)
        assert overall["win_rate"] == 0.0
        assert overall["trade_count"] == 0

    def test_annual_return_and_sharpe_numerical(self):
        """
        用已知数值验证年化收益和夏普比率计算公式。
        净值序列：252个交易日，从1.0线性增长到1.15（年化收益≈15%）。
        """
        import math
        n = 252
        navs = {date(2024, 1, 1) + dt.timedelta(days=i): 1.0 + 0.15 * i / (n - 1) for i in range(n)}
        nav = pd.Series(navs)
        trades = [make_trade(0.02)]  # 至少一笔交易，避免空列表短路
        calc = MetricsCalculator()
        overall, _ = calc.compute(trades, nav)
        # 年化收益应约为 15%
        assert overall["annual_return"] == pytest.approx(0.15, abs=0.01)
        # 夏普比率：收益(0.15) - 无风险(0.02) = 0.13，除以年化波动率
        # 线性增长序列每日收益几乎相同，波动率接近0，夏普会很高，只验证 > 0
        assert overall["sharpe_ratio"] > 0
```

- [ ] **Step 2: 运行测试，确认 FAIL**

```bash
pytest tests/backtest/test_metrics.py -v
```

Expected: 5 tests FAIL with ImportError

- [ ] **Step 3: 实现 backtest/metrics.py**

```python
# backtest/metrics.py
from __future__ import annotations

from typing import Dict, List, Tuple

import numpy as np
import pandas as pd

from backtest import TradeRecord


class MetricsCalculator:
    """统计指标计算器（无状态）。"""

    def compute(
        self,
        trades: List[TradeRecord],
        daily_nav: pd.Series,
        risk_free_rate: float = 0.02,
    ) -> Tuple[Dict[str, float], Dict[str, Dict[str, float]]]:
        """
        计算总体指标和按信号分组指标。

        Returns:
            (overall_metrics, by_signal)
        """
        overall = self._overall(trades, daily_nav, risk_free_rate)
        by_signal = self._by_signal(trades)
        return overall, by_signal

    def _overall(
        self,
        trades: List[TradeRecord],
        daily_nav: pd.Series,
        risk_free_rate: float,
    ) -> Dict[str, float]:
        n = len(trades)
        if n == 0:
            return {
                "win_rate": 0.0, "annual_return": 0.0,
                "max_drawdown": 0.0, "sharpe_ratio": 0.0,
                "pnl_ratio": 0.0, "trade_count": 0.0,
            }

        wins = [t for t in trades if t.pnl_ratio > 0]
        win_rate = len(wins) / n

        # 年化收益
        n_days = len(daily_nav)
        if n_days > 1 and daily_nav.iloc[-1] > 0 and daily_nav.iloc[0] > 0:
            annual_return = (daily_nav.iloc[-1] / daily_nav.iloc[0]) ** (252 / (n_days - 1)) - 1
        else:
            annual_return = 0.0

        # 最大回撤
        rolling_max = daily_nav.cummax()
        drawdowns = (rolling_max - daily_nav) / rolling_max.replace(0, np.nan)
        max_drawdown = float(drawdowns.max()) if not drawdowns.empty else 0.0

        # 夏普比率
        daily_returns = daily_nav.pct_change().dropna()
        std = float(daily_returns.std())
        if len(daily_returns) > 1 and std > 0:
            sharpe = (annual_return - risk_free_rate) / (std * np.sqrt(252))
        else:
            sharpe = 0.0

        # 盈亏比
        losses = [t for t in trades if t.pnl_ratio < 0]
        if wins and losses:
            avg_win = float(np.mean([t.pnl_ratio for t in wins]))
            avg_loss = abs(float(np.mean([t.pnl_ratio for t in losses])))
            pnl_ratio = avg_win / avg_loss if avg_loss > 0 else 0.0
        else:
            pnl_ratio = 0.0

        return {
            "win_rate": win_rate,
            "annual_return": annual_return,
            "max_drawdown": max_drawdown,
            "sharpe_ratio": sharpe,
            "pnl_ratio": pnl_ratio,
            "trade_count": float(n),
        }

    def _by_signal(self, trades: List[TradeRecord]) -> Dict[str, Dict[str, float]]:
        result = {}
        for sig in ("A", "B", "C"):
            group = [t for t in trades if t.signal_type == sig]
            if not group:
                result[sig] = {"win_rate": 0.0, "trade_count": 0.0, "avg_pnl": 0.0}
            else:
                wins = [t for t in group if t.pnl_ratio > 0]
                result[sig] = {
                    "win_rate": len(wins) / len(group),
                    "trade_count": float(len(group)),
                    "avg_pnl": float(np.mean([t.pnl_ratio for t in group])),
                }
        return result
```

- [ ] **Step 4: 运行测试，确认 PASS**

```bash
pytest tests/backtest/test_metrics.py -v
```

Expected: 5 tests PASS

- [ ] **Step 5: Commit**

```bash
git add backtest/metrics.py tests/backtest/test_metrics.py
git commit -m "feat: 实现 MetricsCalculator，通过5项单元测试"
```

---

## Task 6: BacktestEngine 主循环

**Files:**
- Create: `backtest/engine.py`
- Create: `tests/backtest/test_engine.py`

- [ ] **Step 1: 写最小集成测试（用 mock callables）**

```python
# tests/backtest/test_engine.py
from __future__ import annotations

from datetime import date
from typing import List, Tuple
from unittest.mock import MagicMock

import pandas as pd
import pytest

from backtest import BacktestResult, TradeRecord
from backtest.engine import BacktestEngine
from risk import SizedOrder
from signals import SignalResult
from tests.backtest.conftest import make_exit_min1_bars, make_exit_min5_bars


QUERY_DATE_1 = date(2025, 3, 3)
QUERY_DATE_2 = date(2025, 3, 4)


def make_signal(code: str = "000001.XSHE", sig_type: str = "A") -> SignalResult:
    return SignalResult(code=code, signal_type=sig_type, score=0.8, query_date=QUERY_DATE_1)


class TestBacktestEngine:

    def _make_engine(self, params):
        return BacktestEngine(params)

    def _make_data_fn(self, code: str):
        """返回平淡无奇的分钟数据（不触发任何出场条件）。"""
        def data_fn(c, d):
            min1 = make_exit_min1_bars(c, d, closes=[100.5] * 236)
            min5 = make_exit_min5_bars(c, d)
            return min1, min5
        return data_fn

    def test_run_returns_backtest_result(self, sample_params):
        """引擎跑通两个交易日，返回 BacktestResult 结构正确。"""
        engine = self._make_engine(sample_params)
        trading_days = [QUERY_DATE_1, QUERY_DATE_2]

        # 信号函数：第一日返回一个信号，第二日无信号
        def signal_fn(d):
            if d == QUERY_DATE_1:
                return [make_signal()]
            return []

        # 盘面过滤：直接通过
        def intraday_filter_fn(codes, d):
            return codes

        # 市场状态：正常
        def market_regime_fn(d):
            return "NORMAL"

        # 数据函数
        data_fn = self._make_data_fn("000001.XSHE")

        # 收盘价函数
        def prev_close_fn(code, d):
            return 100.0

        # 日线 bar 函数（用于跌停检测）
        def daily_bar_fn(code, d):
            return pd.Series({"open": 100.0, "close": 100.5, "is_limit_down": False})

        result = engine.run(
            start_date=QUERY_DATE_1,
            end_date=QUERY_DATE_2,
            trading_days=trading_days,
            signal_fn=signal_fn,
            intraday_filter_fn=intraday_filter_fn,
            market_regime_fn=market_regime_fn,
            data_fn=data_fn,
            prev_close_fn=prev_close_fn,
            daily_bar_fn=daily_bar_fn,
        )

        assert isinstance(result, BacktestResult)
        assert isinstance(result.daily_nav, pd.Series)
        assert len(result.daily_nav) == 2
        assert result.daily_nav.iloc[0] == pytest.approx(1.0, rel=0.01)

    def test_paused_regime_skips_opening(self, sample_params):
        """市场状态 PAUSED 时不开仓。"""
        engine = self._make_engine(sample_params)
        trading_days = [QUERY_DATE_1]

        def signal_fn(d):
            return [make_signal()]

        result = engine.run(
            start_date=QUERY_DATE_1,
            end_date=QUERY_DATE_1,
            trading_days=trading_days,
            signal_fn=signal_fn,
            intraday_filter_fn=lambda codes, d: codes,
            market_regime_fn=lambda d: "PAUSED",
            data_fn=self._make_data_fn("000001.XSHE"),
            prev_close_fn=lambda code, d: 100.0,
            daily_bar_fn=lambda code, d: pd.Series({"open": 100.0, "close": 100.5, "is_limit_down": False}),
        )

        # PAUSED 状态下不开仓，无交易记录
        assert len(result.trades) == 0
```

- [ ] **Step 2: 运行测试，确认 FAIL**

```bash
pytest tests/backtest/test_engine.py -v
```

Expected: FAIL with ImportError

**注：与 spec 的两处有意偏离**

1. **删除 `risk_fn` 参数**：spec 将 M4 调用抽象为 `risk_fn` callable，但实现中 M4 的 `CircuitBreaker` 和 `PositionSizer` 是无状态类，在 engine 内部直接实例化更清晰，避免调用方自己维护 `RiskState` 传递链。
2. **新增 `daily_bar_fn` 参数**：用于获取当日日线 bar（含 `is_limit_down` 标记和开盘价），这是跌停检测的必要数据来源，spec 未明确说明但实现必须有。

- [ ] **Step 3: 实现 backtest/engine.py**

```python
# backtest/engine.py
from __future__ import annotations

import datetime as dt
from datetime import date
from typing import Callable, Dict, List, Optional, Tuple

import pandas as pd

from backtest import BacktestResult, OpenPosition, TradeRecord
from backtest.exit_tracker import ExitTracker
from backtest.metrics import MetricsCalculator
from backtest.portfolio import PortfolioState
from risk import Portfolio, Position, RiskState, SizedOrder
from risk.circuit import CircuitBreaker
from risk.position import PositionSizer
from signals import SignalResult


class BacktestEngine:
    """
    回测主引擎：逐日驱动，调用 M1-M4 模块，产出 BacktestResult。

    每日循环步骤：
    1. 处理昨日 limit_down_pending 持仓（以当日开盘价出场）
    2. 递增所有 active 持仓的 hold_days
    3. 获取当日信号，通过盘面过滤
    4. 加载分钟数据，运行 ExitTracker 处理持仓
    5. 通过 M4 计算仓位，执行开仓
    6. 记录当日净值
    """

    def __init__(self, params: dict) -> None:
        self._params = params
        self._buy_cost = params["backtest"]["buy_cost_rate"]
        self._sell_cost = params["backtest"]["sell_cost_rate"]
        self._initial_cash = params["backtest"].get("initial_cash", 1_000_000)

    def run(
        self,
        start_date: date,
        end_date: date,
        trading_days: List[date],
        signal_fn: Callable[[date], List[SignalResult]],
        intraday_filter_fn: Callable[[List[str], date], List[str]],
        market_regime_fn: Callable[[date], str],
        data_fn: Callable[[str, date], Tuple[pd.DataFrame, pd.DataFrame]],
        prev_close_fn: Callable[[str, date], float],
        daily_bar_fn: Callable[[str, date], pd.Series],
    ) -> BacktestResult:
        """
        逐日驱动回测。

        signal_fn(date) → List[SignalResult]：当日日线信号（已过 M3a）
        intraday_filter_fn(codes, date) → List[str]：M3b 盘面过滤（内部自行加载数据）
        market_regime_fn(date) → str："NORMAL"/"REDUCED"/"PAUSED"
        data_fn(code, date) → (min1_bars, min5_bars)：按需加载当日分钟数据
        prev_close_fn(code, date) → float：昨日收盘价（用于开仓 raw price）
        daily_bar_fn(code, date) → pd.Series：当日日线 bar（含 open, is_limit_down）
        """
        portfolio = PortfolioState(self._initial_cash)
        exit_tracker = ExitTracker()
        circuit_breaker = CircuitBreaker()
        position_sizer = PositionSizer()

        risk_state = RiskState()
        trades: List[TradeRecord] = []
        daily_nav_dict: Dict[date, float] = {}

        days_in_range = [d for d in trading_days if start_date <= d <= end_date]
        prev_date: Optional[date] = None

        for trading_day in days_in_range:
            # ── 步骤1：处理昨日跌停挂单 ──────────────────────────────────
            for code in list(portfolio.positions.keys()):
                pos = portfolio.positions[code]
                if pos.status == "limit_down_pending":
                    daily_bar = daily_bar_fn(code, trading_day)
                    open_price = float(daily_bar["open"])
                    record = portfolio.close_position(
                        code, open_price, self._sell_cost, trading_day, "limit_down_exit"
                    )
                    trades.append(record)
                    risk_state = self._update_risk_state(risk_state, record, trading_day, prev_date)

            # ── 步骤2：递增 active 持仓 hold_days ────────────────────────
            for code in list(portfolio.positions.keys()):
                if portfolio.positions[code].status == "active":
                    portfolio.increment_hold_days(code)

            # ── 步骤3：获取当日信号 ───────────────────────────────────────
            regime = market_regime_fn(trading_day)
            passing_signals: List[SignalResult] = []

            if regime != "PAUSED":
                all_signals = signal_fn(trading_day)
                if all_signals:
                    signal_codes = [s.code for s in all_signals]
                    passing_codes = intraday_filter_fn(signal_codes, trading_day)
                    passing_set = set(passing_codes)
                    passing_signals = [
                        s for s in all_signals
                        if s.code in passing_set and s.code not in portfolio.positions
                    ]

            # ── 步骤4：运行 ExitTracker ───────────────────────────────────
            closing_prices: Dict[str, float] = {}
            for code in list(portfolio.positions.keys()):
                pos = portfolio.positions.get(code)
                if pos is None or pos.status != "active":
                    continue
                try:
                    min1, min5 = data_fn(code, trading_day)
                    daily_bar = daily_bar_fn(code, trading_day)
                    is_ld = bool(daily_bar.get("is_limit_down", False))
                except Exception:
                    continue

                exit_event, new_peak, new_trailing = exit_tracker.simulate_day(
                    pos, min1, min5, self._params, is_limit_down=is_ld
                )

                if exit_event is not None:
                    record = portfolio.close_position(
                        code, exit_event.exit_price, self._sell_cost, trading_day, exit_event.exit_reason
                    )
                    trades.append(record)
                    risk_state = self._update_risk_state(risk_state, record, trading_day, prev_date)
                else:
                    new_status = "limit_down_pending" if is_ld else "active"
                    portfolio.update_position_state(code, new_peak, new_trailing, new_status)
                    if not min1.empty:
                        closing_prices[code] = float(min1.iloc[-1]["close"])

            # ── 步骤5：开仓 ──────────────────────────────────────────────
            if passing_signals:
                m4_portfolio = self._to_m4_portfolio(portfolio, closing_prices)
                allowed, risk_ratio, _ = circuit_breaker.check(risk_state)
                orders: List[SizedOrder] = position_sizer.compute(
                    passing_signals, m4_portfolio, regime, allowed, risk_ratio
                )
                for order in orders:
                    if order.code in portfolio.positions:
                        continue
                    raw_price = prev_close_fn(order.code, trading_day)
                    try:
                        portfolio.open_position(order, raw_price, self._buy_cost, trading_day)
                    except ValueError:
                        pass  # 仓位太小，跳过

            # ── 步骤6：记录净值 ───────────────────────────────────────────
            # 未出场持仓用最后1分钟收盘价估值；无数据时用买入价
            for code, pos in portfolio.positions.items():
                if code not in closing_prices:
                    closing_prices[code] = pos.buy_price
            daily_nav_dict[trading_day] = portfolio.nav(closing_prices)

            # 周/月边界重置 risk_state
            risk_state = self._reset_risk_state_if_needed(risk_state, trading_day, prev_date)
            prev_date = trading_day

        # ── 生成 BacktestResult ───────────────────────────────────────────
        if daily_nav_dict:
            nav_series = pd.Series(daily_nav_dict) / self._initial_cash
        else:
            nav_series = pd.Series(dtype=float)

        calc = MetricsCalculator()
        metrics, by_signal = calc.compute(trades, nav_series)
        return BacktestResult(trades=trades, daily_nav=nav_series, metrics=metrics, by_signal=by_signal)

    # ── 内部辅助方法 ───────────────────────────────────────────────────────

    def _update_risk_state(
        self,
        state: RiskState,
        record: TradeRecord,
        today: date,
        prev_date: Optional[date],
    ) -> RiskState:
        """更新连续亏损计数和周/月累计盈亏。保本计入亏损。"""
        new_consecutive = state.consecutive_losses + 1 if record.pnl_ratio <= 0 else 0
        new_weekly = state.weekly_pnl_ratio + record.pnl_ratio
        new_monthly = state.monthly_pnl_ratio + record.pnl_ratio
        return RiskState(
            weekly_pnl_ratio=new_weekly,
            monthly_pnl_ratio=new_monthly,
            consecutive_losses=new_consecutive,
        )

    def _reset_risk_state_if_needed(
        self, state: RiskState, today: date, prev_date: Optional[date]
    ) -> RiskState:
        """在周/月边界重置累计盈亏。"""
        if prev_date is None:
            return state
        new_weekly = state.weekly_pnl_ratio
        new_monthly = state.monthly_pnl_ratio
        # 新的一周（周一）
        if today.weekday() == 0:
            new_weekly = 0.0
        # 新的一月
        if today.month != prev_date.month:
            new_monthly = 0.0
        return RiskState(
            weekly_pnl_ratio=new_weekly,
            monthly_pnl_ratio=new_monthly,
            consecutive_losses=state.consecutive_losses,
        )

    def _to_m4_portfolio(
        self, portfolio: PortfolioState, current_prices: Dict[str, float]
    ) -> Portfolio:
        """将 PortfolioState 转换为 M4 的 Portfolio 快照。"""
        positions = [
            Position(
                code=pos.code,
                cost_price=pos.buy_price,
                current_price=current_prices.get(pos.code, pos.buy_price),
                quantity=pos.shares,
                days_held=pos.hold_days,
                signal_type=pos.signal_type,
            )
            for pos in portfolio.positions.values()
        ]
        return Portfolio(
            net_value=portfolio.nav(current_prices),
            positions=positions,
        )
```

- [ ] **Step 4: 运行测试**

```bash
pytest tests/backtest/test_engine.py -v
```

Expected: 2 tests PASS

- [ ] **Step 5: 运行全部测试，确认无回归**

```bash
pytest tests/ -v --tb=short
```

Expected: 全部 PASS

- [ ] **Step 6: Commit**

```bash
git add backtest/engine.py tests/backtest/test_engine.py
git commit -m "feat: 实现 BacktestEngine 主循环，集成 M1-M4 所有模块"
```

---

## Task 7: 最终验收

**Files:**
- Create: `backtest/__init__.py`（确认导出完整）

- [ ] **Step 1: 补全 backtest/__init__.py 导出**

确认文件末尾有：

```python
__all__ = ["ExitEvent", "OpenPosition", "TradeRecord", "BacktestResult"]
```

- [ ] **Step 2: 运行全套测试**

```bash
cd ~/PycharmProjects/quant-a-shares && source bin/activate
pytest tests/ -v --tb=short 2>&1 | tail -20
```

Expected: 全部 PASS，无 FAIL / ERROR

- [ ] **Step 3: 检查 backtest 模块覆盖率**

```bash
pytest tests/backtest/ --cov=backtest --cov-report=term-missing
```

Expected: `backtest/portfolio.py` ≥ 95%，`backtest/exit_tracker.py` ≥ 90%，`backtest/metrics.py` ≥ 95%

- [ ] **Step 4: 检查总体测试数量**

```bash
pytest tests/ --co -q 2>&1 | tail -5
```

Expected: 总测试数 ≥ 155（原 134 + 新增约 22+）

- [ ] **Step 5: 最终 Commit**

```bash
git add -u
git commit -m "feat: M5 回测引擎完整实现，所有测试通过"
```
