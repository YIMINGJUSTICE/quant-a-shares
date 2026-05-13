# ExitSignal MVP Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 给量化回测系统建一个无状态、可扩展的出场判断器框架，支持「信号驱动 OR 持有 N 日先到者胜」的复合卖出规则，为 Phase 2 多因子叠加期间的多形态出场策略做基建。

**Architecture:** 抽象基类 `ExitSignal` + 数据类 `ExitDecision`；engine 维护 `List[ExitSignal]` 每日按顺序问每个判断器，第一个返回 True 获胜，按 `price_basis` 路由价格（MVP 固定 T+1 开盘）。状态收敛到 Position 对象，ExitSignal 实例无状态可复用。

**Tech Stack:** Python 3.9 / pandas / pytest / 现有 v2 backtest pipeline（`backtest/engine.py` / `pipeline/runner.py` / `run/strategy_registry.py`）

**Spec:** `docs/superpowers/specs/2026-05-11-exit-signal-mvp-design.md`

**预算：** 8.5h / 9 个 Task / ~45 个原子步骤

---

## Task 1: ExitSignal 抽象基类 + ExitDecision 数据类

**Files:**
- Create: `signals/exit/__init__.py`
- Create: `signals/exit/base.py`
- Create: `tests/signals/exit/__init__.py`
- Create: `tests/signals/exit/test_base.py`

- [ ] **Step 1.1: 写失败测试 `test_base.py`**

```python
# tests/signals/exit/test_base.py
"""ExitSignal 抽象基类 + ExitDecision 数据类的契约测试。"""
import pytest
import pandas as pd
from signals.exit.base import ExitSignal, ExitDecision


class TestExitDecision:
    def test_default_price_basis_is_next_open(self):
        d = ExitDecision(should_exit=True, reason="x")
        assert d.price_basis == "next_open"

    def test_explicit_today_close_basis(self):
        d = ExitDecision(should_exit=True, reason="x", price_basis="today_close")
        assert d.price_basis == "today_close"

    def test_fields_are_present(self):
        d = ExitDecision(should_exit=False, reason="")
        assert d.should_exit is False
        assert d.reason == ""


class TestExitSignalAbstract:
    def test_cannot_instantiate_abstract(self):
        with pytest.raises(TypeError, match="abstract"):
            ExitSignal()

    def test_subclass_must_implement_should_exit(self):
        class Incomplete(ExitSignal):
            pass
        with pytest.raises(TypeError, match="abstract"):
            Incomplete()

    def test_subclass_with_should_exit_can_instantiate(self):
        class OK(ExitSignal):
            def should_exit(self, position, today_row):
                return ExitDecision(False, "")
        instance = OK()
        result = instance.should_exit(None, pd.Series())
        assert result.should_exit is False
```

- [ ] **Step 1.2: 跑测试确认失败**

Run: `pytest tests/signals/exit/test_base.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'signals.exit'`

- [ ] **Step 1.3: 写最小实现**

```python
# signals/exit/__init__.py
"""ExitSignal 出场判断器框架（参见 docs/superpowers/specs/2026-05-11-exit-signal-mvp-design.md）。"""
from signals.exit.base import ExitSignal, ExitDecision

__all__ = ["ExitSignal", "ExitDecision"]
```

```python
# signals/exit/base.py
"""ExitSignal 抽象基类 + ExitDecision 数据类。

设计原则：
- 无状态判断器：所有内部状态（peak_price/hold_days 等）写入 Position 对象
- ExitSignal 实例可被多个 Position 复用（线程安全 / 测试简单）
- 子类必须实现 should_exit(position, today_row) -> ExitDecision

详细设计：docs/superpowers/specs/2026-05-11-exit-signal-mvp-design.md 第 4 节
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

import pandas as pd


@dataclass
class ExitDecision:
    """出场决策。should_exit=True 时按 price_basis 决定卖出价格。"""
    should_exit: bool
    reason: str                       # 写入 trade.exit_reason 字段
    price_basis: str = "next_open"    # MVP 固定 "next_open"；预留 "today_close"


class ExitSignal(ABC):
    """无状态出场判断器。

    子类约定：
    - 不允许持有任何与 Position 绑定的状态
    - 仅读 today_row 的字段，不能访问历史数据或 engine 上下文
    - 不变量违反时 should_exit 必须 fail-fast (raise ValueError) 而非静默返回 False
    """

    @abstractmethod
    def should_exit(self, position, today_row: pd.Series) -> ExitDecision:
        """判断是否应在 T+1 开盘卖出。

        Args:
            position: 持仓对象（含 code/buy_price/hold_days/buy_date 等）
            today_row: T 日 daily_bars 截面行（含预计算列 _dif/_dea/_dif_prev/_dea_prev）

        Returns:
            ExitDecision(should_exit, reason, price_basis)
        """
        ...
```

```python
# tests/signals/exit/__init__.py
# (空文件)
```

- [ ] **Step 1.4: 跑测试确认通过**

Run: `pytest tests/signals/exit/test_base.py -v`
Expected: 6 passed

- [ ] **Step 1.5: Commit**

```bash
cd ~/PycharmProjects/quant-a-shares
git add signals/exit/__init__.py signals/exit/base.py tests/signals/exit/__init__.py tests/signals/exit/test_base.py
git commit -m "feat(exit): add ExitSignal abstract base + ExitDecision dataclass

为 Phase 2 多形态出场策略建基建。无状态判断器，状态收敛到 Position。
设计 spec: docs/superpowers/specs/2026-05-11-exit-signal-mvp-design.md
"
```

---

## Task 2: FixedHoldExit 子类

**Files:**
- Create: `signals/exit/fixed_hold.py`
- Create: `tests/signals/exit/test_fixed_hold.py`

- [ ] **Step 2.1: 写失败测试**

```python
# tests/signals/exit/test_fixed_hold.py
"""FixedHoldExit 的单元测试。覆盖 hold_days 边界、reason 字段、price_basis 默认值。"""
from dataclasses import dataclass

import pandas as pd
import pytest

from signals.exit.fixed_hold import FixedHoldExit


@dataclass
class FakePosition:
    """轻量 Position 替身，只暴露 FixedHoldExit 需要的字段。"""
    hold_days: int


class TestConstruction:
    def test_valid_hold_days(self):
        e = FixedHoldExit(hold_days=5)
        assert e.hold_days == 5

    def test_hold_days_zero_raises(self):
        with pytest.raises(ValueError, match=">= 1"):
            FixedHoldExit(hold_days=0)

    def test_hold_days_negative_raises(self):
        with pytest.raises(ValueError, match=">= 1"):
            FixedHoldExit(hold_days=-1)


class TestShouldExit:
    @pytest.fixture
    def empty_row(self):
        return pd.Series(dtype=float)

    def test_not_exit_before_hold_days(self, empty_row):
        e = FixedHoldExit(hold_days=5)
        result = e.should_exit(FakePosition(hold_days=3), empty_row)
        assert result.should_exit is False
        assert result.reason == ""

    def test_exit_at_hold_days_boundary(self, empty_row):
        e = FixedHoldExit(hold_days=5)
        result = e.should_exit(FakePosition(hold_days=5), empty_row)
        assert result.should_exit is True
        assert result.reason == "fixed_hold_5d"
        assert result.price_basis == "next_open"

    def test_exit_when_exceeds_hold_days(self, empty_row):
        e = FixedHoldExit(hold_days=5)
        result = e.should_exit(FakePosition(hold_days=10), empty_row)
        assert result.should_exit is True

    def test_reason_includes_hold_days_value(self, empty_row):
        e = FixedHoldExit(hold_days=30)
        result = e.should_exit(FakePosition(hold_days=30), empty_row)
        assert result.reason == "fixed_hold_30d"
```

- [ ] **Step 2.2: 跑测试确认失败**

Run: `pytest tests/signals/exit/test_fixed_hold.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'signals.exit.fixed_hold'`

- [ ] **Step 2.3: 写实现**

```python
# signals/exit/fixed_hold.py
"""FixedHoldExit：持有 N 日后强制 T+1 开盘出场。

这是兜底机制——防止 SignalDrivenExit 的信号永不触发导致永久持仓。
也等价于现有 ep01-11 的"持有 N 日"逻辑（回归测试基准）。
"""
from __future__ import annotations

import pandas as pd

from signals.exit.base import ExitSignal, ExitDecision


class FixedHoldExit(ExitSignal):
    """持有 N 日后强制 T+1 开盘出场。"""

    def __init__(self, hold_days: int):
        if hold_days < 1:
            raise ValueError(f"hold_days must be >= 1, got {hold_days}")
        self.hold_days = hold_days

    def should_exit(self, position, today_row: pd.Series) -> ExitDecision:
        if position.hold_days >= self.hold_days:
            return ExitDecision(
                should_exit=True,
                reason=f"fixed_hold_{self.hold_days}d",
                price_basis="next_open",
            )
        return ExitDecision(should_exit=False, reason="")
```

- [ ] **Step 2.4: 跑测试确认通过**

Run: `pytest tests/signals/exit/test_fixed_hold.py -v`
Expected: 7 passed

- [ ] **Step 2.5: 同步导出到 signals/exit/__init__.py**

修改 `signals/exit/__init__.py`：

```python
"""ExitSignal 出场判断器框架（参见 docs/superpowers/specs/2026-05-11-exit-signal-mvp-design.md）。"""
from signals.exit.base import ExitSignal, ExitDecision
from signals.exit.fixed_hold import FixedHoldExit

__all__ = ["ExitSignal", "ExitDecision", "FixedHoldExit"]
```

- [ ] **Step 2.6: Commit**

```bash
git add signals/exit/fixed_hold.py signals/exit/__init__.py tests/signals/exit/test_fixed_hold.py
git commit -m "feat(exit): add FixedHoldExit subclass with N-day timeout

兜底机制，防止信号永不触发导致永久持仓。
等价于现有 ep01-11 的'持有 N 日'逻辑（回归测试基准）。
"
```

---

## Task 3: SignalDrivenExit 子类（MVP 只实现 dif_cross_below_dea）

**Files:**
- Create: `signals/exit/signal_driven.py`
- Create: `tests/signals/exit/test_signal_driven.py`

- [ ] **Step 3.1: 写失败测试**

```python
# tests/signals/exit/test_signal_driven.py
"""SignalDrivenExit 单元测试。覆盖 check 校验 + MACD 死叉真假叉条件矩阵 + NaN 安全。"""
from dataclasses import dataclass

import numpy as np
import pandas as pd
import pytest

from signals.exit.signal_driven import SignalDrivenExit


@dataclass
class FakePosition:
    hold_days: int = 5  # 任意值，SignalDrivenExit 不读 position


def make_row(dif=None, dea=None, dif_prev=None, dea_prev=None):
    """构造一个 today_row，缺省值用 np.nan。"""
    return pd.Series({
        "_dif": np.nan if dif is None else dif,
        "_dea": np.nan if dea is None else dea,
        "_dif_prev": np.nan if dif_prev is None else dif_prev,
        "_dea_prev": np.nan if dea_prev is None else dea_prev,
    })


class TestConstruction:
    def test_valid_check(self):
        e = SignalDrivenExit(check="dif_cross_below_dea")
        assert e.check == "dif_cross_below_dea"

    def test_unsupported_check_raises(self):
        with pytest.raises(ValueError, match="unknown check"):
            SignalDrivenExit(check="ma_cross_below")  # 未在 MVP SUPPORTED_CHECKS

    def test_typo_check_raises(self):
        with pytest.raises(ValueError, match="unknown check"):
            SignalDrivenExit(check="dif_below_dea")  # 漏字


class TestMACDDeathCross:
    """check='dif_cross_below_dea' 的真假叉条件矩阵。

    死叉定义：T-1 日 DIF >= DEA（在 DEA 上方），T 日 DIF < DEA（下穿）
    """

    @pytest.fixture
    def signal(self):
        return SignalDrivenExit(check="dif_cross_below_dea")

    @pytest.fixture
    def position(self):
        return FakePosition()

    def test_true_death_cross(self, signal, position):
        """昨日上方 → 今日下方 = 死叉触发。"""
        row = make_row(dif=0.5, dea=1.0, dif_prev=1.2, dea_prev=1.0)
        result = signal.should_exit(position, row)
        assert result.should_exit is True
        assert result.reason == "dif_cross_below_dea"
        assert result.price_basis == "next_open"

    def test_boundary_dif_prev_equals_dea_prev(self, signal, position):
        """昨日 DIF == DEA（恰好接触），今日 DIF < DEA：算死叉（>= 是 inclusive）。"""
        row = make_row(dif=0.5, dea=1.0, dif_prev=1.0, dea_prev=1.0)
        result = signal.should_exit(position, row)
        assert result.should_exit is True

    def test_no_cross_both_days_above(self, signal, position):
        """两天都 DIF > DEA，无死叉。"""
        row = make_row(dif=1.5, dea=1.0, dif_prev=1.2, dea_prev=1.0)
        result = signal.should_exit(position, row)
        assert result.should_exit is False

    def test_no_cross_both_days_below(self, signal, position):
        """两天都 DIF < DEA，无死叉（已经在下方）。"""
        row = make_row(dif=0.3, dea=1.0, dif_prev=0.5, dea_prev=1.0)
        result = signal.should_exit(position, row)
        assert result.should_exit is False

    def test_no_cross_today_equals(self, signal, position):
        """今日 DIF == DEA（恰好接触但未下穿），不算死叉。"""
        row = make_row(dif=1.0, dea=1.0, dif_prev=1.2, dea_prev=1.0)
        result = signal.should_exit(position, row)
        assert result.should_exit is False

    def test_reverse_golden_cross(self, signal, position):
        """金叉（下方上穿）不是死叉。"""
        row = make_row(dif=1.5, dea=1.0, dif_prev=0.5, dea_prev=1.0)
        result = signal.should_exit(position, row)
        assert result.should_exit is False

    def test_nan_dif_today_no_exit(self, signal, position):
        """NaN 安全：今日 DIF 是 NaN（数据缺失），不触发出场。"""
        row = make_row(dif=None, dea=1.0, dif_prev=1.2, dea_prev=1.0)
        result = signal.should_exit(position, row)
        assert result.should_exit is False

    def test_nan_dif_prev_no_exit(self, signal, position):
        """NaN 安全：昨日 DIF 是 NaN（开仓初期），不触发出场。"""
        row = make_row(dif=0.5, dea=1.0, dif_prev=None, dea_prev=1.0)
        result = signal.should_exit(position, row)
        assert result.should_exit is False

    def test_missing_columns_no_exit(self, signal, position):
        """容错：today_row 完全缺这些列（如错误调用），不触发出场。"""
        row = pd.Series({"date": "2024-01-01", "close": 100.0})
        result = signal.should_exit(position, row)
        assert result.should_exit is False
```

- [ ] **Step 3.2: 跑测试确认失败**

Run: `pytest tests/signals/exit/test_signal_driven.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'signals.exit.signal_driven'`

- [ ] **Step 3.3: 写实现**

```python
# signals/exit/signal_driven.py
"""SignalDrivenExit：根据预计算指标列触发的信号驱动出场。

MVP 只实现 check='dif_cross_below_dea'（MACD 死叉）。
未来按需在 should_exit 里加 elif 分支并扩展 SUPPORTED_CHECKS。

设计 spec: docs/superpowers/specs/2026-05-11-exit-signal-mvp-design.md 第 5 节
"""
from __future__ import annotations

import pandas as pd

from signals.exit.base import ExitSignal, ExitDecision


class SignalDrivenExit(ExitSignal):
    """基于 today_row 预计算列触发的出场判定器。"""

    SUPPORTED_CHECKS = {"dif_cross_below_dea"}

    def __init__(self, check: str):
        if check not in self.SUPPORTED_CHECKS:
            raise ValueError(
                f"unknown check: {check!r}; supported: {self.SUPPORTED_CHECKS}"
            )
        self.check = check

    def should_exit(self, position, today_row: pd.Series) -> ExitDecision:
        if self.check == "dif_cross_below_dea":
            return self._check_dif_cross_below_dea(today_row)
        # 未来加新 check 时在此 elif
        return ExitDecision(should_exit=False, reason="")

    def _check_dif_cross_below_dea(self, today_row: pd.Series) -> ExitDecision:
        """MACD 死叉：T-1 日 DIF >= DEA，T 日 DIF < DEA。"""
        d_prev = today_row.get("_dif_prev")
        e_prev = today_row.get("_dea_prev")
        d_now  = today_row.get("_dif")
        e_now  = today_row.get("_dea")
        if not (pd.notna(d_prev) and pd.notna(e_prev) and pd.notna(d_now) and pd.notna(e_now)):
            return ExitDecision(should_exit=False, reason="")
        if d_prev >= e_prev and d_now < e_now:
            return ExitDecision(
                should_exit=True,
                reason="dif_cross_below_dea",
                price_basis="next_open",
            )
        return ExitDecision(should_exit=False, reason="")
```

- [ ] **Step 3.4: 跑测试确认通过**

Run: `pytest tests/signals/exit/test_signal_driven.py -v`
Expected: 13 passed

- [ ] **Step 3.5: 同步导出到 signals/exit/__init__.py**

```python
# signals/exit/__init__.py
"""ExitSignal 出场判断器框架（参见 docs/superpowers/specs/2026-05-11-exit-signal-mvp-design.md）。"""
from signals.exit.base import ExitSignal, ExitDecision
from signals.exit.fixed_hold import FixedHoldExit
from signals.exit.signal_driven import SignalDrivenExit

__all__ = ["ExitSignal", "ExitDecision", "FixedHoldExit", "SignalDrivenExit"]
```

- [ ] **Step 3.6: Commit**

```bash
git add signals/exit/signal_driven.py signals/exit/__init__.py tests/signals/exit/test_signal_driven.py
git commit -m "feat(exit): add SignalDrivenExit with dif_cross_below_dea (MACD death cross)

MVP 只支持 MACD 死叉，未来 elif 分支扩展（ma_cross_below / rsi_cross_above_70 等）。
NaN 安全 + SUPPORTED_CHECKS fail-fast 校验。
"
```

---

## Task 4: 导出 ep03/ep05/ep11 baseline NAV

**Files:**
- Create: `scripts/export_baseline_nav.py`
- Create: `tests/fixtures/baseline_nav/ep03_baseline.json`（由脚本生成）
- Create: `tests/fixtures/baseline_nav/ep05_baseline.json`（由脚本生成）
- Create: `tests/fixtures/baseline_nav/ep11_baseline.json`（由脚本生成）

**Why this task：** 改造 engine 之前先冻结改造前的 NAV 序列。Task 7 回归测试用这些 JSON 作为断言来源（差值 ≤ 1e-6）。

- [ ] **Step 4.1: 写导出脚本**

```python
# scripts/export_baseline_nav.py
"""导出 ep03/ep05/ep11 改造前的 NAV 序列，作为 Task 7 回归测试基准。

改造 engine.py step 4 之前**必须先跑这个脚本**，否则没有 baseline 对照。

用法：
    cd ~/PycharmProjects/quant-a-shares
    source venv/bin/activate
    python scripts/export_baseline_nav.py

输出：tests/fixtures/baseline_nav/ep{03,05,11}_baseline.json
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

EPISODES = [
    ("ep03-macd", "ep03"),
    ("ep05-breakout", "ep05"),
    ("ep11-rsi", "ep11"),
]

FIXTURES_DIR = ROOT / "tests" / "fixtures" / "baseline_nav"


def extract_nav_from_cards_html(cards_html_path: Path) -> list[float]:
    """从 output/ep{NN}-{key}/cards.html 抽取嵌入的 nav_data_json。"""
    text = cards_html_path.read_text(encoding="utf-8")
    m = re.search(r'const data\s*=\s*(\[[\d.,e\s\-]+\])', text)
    if not m:
        raise RuntimeError(f"cards.html 里找不到 nav_data: {cards_html_path}")
    return json.loads(m.group(1))


def main() -> None:
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    for output_dir, key in EPISODES:
        cards_path = ROOT / "output" / output_dir / "cards.html"
        if not cards_path.exists():
            raise RuntimeError(
                f"{cards_path} 不存在。请先跑 `python run/cli.py --strategy {key.replace('ep', '')} "
                f"--stage all --hold-days 5` 生成。"
            )
        nav = extract_nav_from_cards_html(cards_path)
        out_path = FIXTURES_DIR / f"{key}_baseline.json"
        out_path.write_text(
            json.dumps({"nav": nav, "n_points": len(nav)}, indent=2),
            encoding="utf-8",
        )
        print(f"✓ {key}: {len(nav)} 个点 → {out_path}")


if __name__ == "__main__":
    main()
```

- [ ] **Step 4.2: 验证 ep03/ep05/ep11 的 output 已存在**

Run: `ls output/ep03-macd/cards.html output/ep05-breakout/cards.html output/ep11-rsi/cards.html`
Expected: 3 个文件都存在（已发布的策略产物）。
如缺失则按提示先跑 `python run/cli.py --strategy <key> --stage all --hold-days 5`。

- [ ] **Step 4.3: 跑导出脚本**

Run: `python scripts/export_baseline_nav.py`
Expected:
```
✓ ep03: 726 个点 → tests/fixtures/baseline_nav/ep03_baseline.json
✓ ep05: 726 个点 → tests/fixtures/baseline_nav/ep05_baseline.json
✓ ep11: 726 个点 → tests/fixtures/baseline_nav/ep11_baseline.json
```

- [ ] **Step 4.4: 验证 JSON 格式正确**

Run: `python -c "import json; d=json.load(open('tests/fixtures/baseline_nav/ep03_baseline.json')); print(d['n_points'], d['nav'][0], d['nav'][-1])"`
Expected: `726 1.0 0.503` 之类（首点是 1.0，末点是策略最终 NAV）

- [ ] **Step 4.5: Commit**

```bash
git add scripts/export_baseline_nav.py tests/fixtures/baseline_nav/
git commit -m "test: freeze ep03/ep05/ep11 NAV baseline for engine refactor regression

改造 engine step 4 之前先冻结 NAV 序列，Task 7 回归测试用这些 JSON 作为基准。
精度：cards.html 嵌入的 nav_data_json 保留 4 位小数。
"
```

---

## Task 5: 改造 `engine.run()` step 4 出场逻辑

**Files:**
- Modify: `backtest/engine.py:38-176`
- Create: `tests/integration/__init__.py`
- Create: `tests/integration/test_engine_with_exits.py`

**Why this task：** 现有 step 4 硬编码 `pos.hold_days >= exit_hold_days`。替换为 ExitSignal 列表循环 + price_basis 路由。`exits=None` 时默认 `[FixedHoldExit(hold_days=1)]`，保持向后兼容。

- [ ] **Step 5.1: 写集成测试（多 ExitSignal 顺序 + price_basis 路由）**

```python
# tests/integration/test_engine_with_exits.py
"""engine.run() step 4 路径的集成测试。

验证：
- 默认 exits=None → FixedHoldExit(hold_days=1) 兜底
- 自定义 exits=[SignalDrivenExit, FixedHoldExit] 时按顺序问、先到者胜
- 同一天多触发时列表声明顺序裁决
- price_basis="next_open" 走 next_day_open_fn
"""
from datetime import date
from typing import Optional

import pandas as pd
import pytest

from backtest.engine import BacktestEngine
from signals.exit.fixed_hold import FixedHoldExit
from signals.exit.signal_driven import SignalDrivenExit


@pytest.fixture
def engine_params():
    return {
        "backtest": {
            "buy_cost_rate": 0.0005,
            "sell_cost_rate": 0.0015,
            "initial_cash": 1_000_000,
        }
    }


@pytest.fixture
def simple_engine(engine_params):
    return BacktestEngine(engine_params)


# 后续 step 5.2 添加更多 fixture 和测试（如有信号触发的多日数据）
# 这里先放个 sanity check
def test_engine_accepts_exits_kwarg(simple_engine):
    """engine.run() 接受 exits 关键字参数（签名改造验证）。"""
    import inspect
    sig = inspect.signature(simple_engine.run)
    assert "exits" in sig.parameters, "engine.run() 应该有 exits 参数"
    # exit_hold_days 应被删除
    assert "exit_hold_days" not in sig.parameters, "exit_hold_days 应该已删除"


def test_default_exits_is_fixed_hold_1d():
    """exits=None 时应使用 [FixedHoldExit(hold_days=1)]（向后兼容）。"""
    # 这个测试通过查看 engine 内部逻辑或暴露的属性验证
    # 实际验证在 Task 7 回归测试中确认 NAV 一致
    pass  # 占位，正式验证在 Task 7
```

- [ ] **Step 5.2: 跑测试确认失败**

Run: `pytest tests/integration/test_engine_with_exits.py -v`
Expected: FAIL — `test_engine_accepts_exits_kwarg` 失败（"engine.run() 应该有 exits 参数"）

- [ ] **Step 5.3: 改 engine.run() 签名**

修改 `backtest/engine.py:38-52`：

```python
    def run(
        self,
        start_date: date,
        end_date: date,
        trading_days: List[date],
        signal_fn: Callable[[date], List[SignalResult]],
        intraday_filter_fn: Optional[Callable[[List[str], date], List[str]]],
        market_regime_fn: Optional[Callable[[date], str]],
        data_fn: Optional[Callable[[str, date], Tuple[pd.DataFrame, pd.DataFrame]]],
        prev_close_fn: Callable[[str, date], float],
        daily_bar_fn: Callable[[str, date], pd.Series],
        simple_exit_mode: bool = False,
        next_day_open_fn: Optional[Callable[[str, date], float]] = None,
        exits: Optional[List["ExitSignal"]] = None,  # ← 替代旧 exit_hold_days
    ) -> BacktestResult:
```

在文件顶部 import：

```python
from signals.exit.base import ExitSignal
from signals.exit.fixed_hold import FixedHoldExit
```

- [ ] **Step 5.4: 改 step 4 出场逻辑**

定位 `backtest/engine.py:146-175`（`if simple_exit_mode:` 块），替换为：

```python
            # ── 步骤4：出场逻辑 ────────────────────────────────────────────────
            closing_prices: Dict[str, float] = {}
            today_closed_trades: List[TradeRecord] = []

            if simple_exit_mode:
                # 默认兜底：未传 exits 时等同旧行为
                active_exits = exits if exits else [FixedHoldExit(hold_days=1)]

                for code in list(portfolio.positions.keys()):
                    pos = portfolio.positions.get(code)
                    if pos is None:
                        continue

                    try:
                        today_row = daily_bar_fn(code, trading_day)
                    except Exception:
                        continue

                    # 按列表顺序问每个 ExitSignal，先到者胜
                    decision = None
                    for exit_signal in active_exits:
                        result = exit_signal.should_exit(pos, today_row)
                        if result.should_exit:
                            decision = result
                            break

                    if decision is not None:
                        # 按 price_basis 路由价格（MVP 只用 next_open）
                        if decision.price_basis == "next_open":
                            exit_price = next_day_open_fn(code, trading_day)
                        elif decision.price_basis == "today_close":
                            exit_price = float(today_row["close"])
                        else:
                            raise ValueError(
                                f"unknown price_basis: {decision.price_basis!r}"
                            )

                        record = portfolio.close_position(
                            code, exit_price, self._sell_cost,
                            trading_day, decision.reason,
                        )
                        trades.append(record)
                        today_closed_trades.append(record)
                        risk_state = self._update_risk_state(risk_state, record)
                    else:
                        # 未离场，记当日收盘价用于 NAV 估值
                        try:
                            closing_prices[code] = float(today_row["close"])
                        except (KeyError, TypeError):
                            closing_prices[code] = portfolio.positions[code].buy_price

                # 日末回填机会成本字段（保持不变）
                for record in today_closed_trades:
                    try:
                        bar = daily_bar_fn(record.code, record.sell_date)
                        record.sell_day_open = record.sell_price
                        record.sell_day_high = float(bar["high"])
                        record.intraday_upside = (
                            (record.sell_day_high - record.sell_price) / record.sell_price
                        )
                    except Exception as e:
                        import warnings
                        warnings.warn(
                            f"机会成本字段回填失败 code={record.code} "
                            f"date={record.sell_date}: {e}"
                        )

            else:
                # ── 原有 ExitTracker 逻辑（保持不变）────────────────────────
                # 不动 simple_exit_mode=False 分支
                ...  # 保留 line 177+ 的原有代码不动
```

⚠️ 实施提示：替换时**保留 line 177+ 的 ExitTracker 分支不变**。只动 `if simple_exit_mode:` 块。

- [ ] **Step 5.5: 跑集成测试确认通过**

Run: `pytest tests/integration/test_engine_with_exits.py -v`
Expected: `test_engine_accepts_exits_kwarg PASSED`

- [ ] **Step 5.6: 跑现有所有单元测试确认无回归**

Run: `pytest tests/ -v --ignore=tests/integration/test_regression_baseline.py`
Expected: 全绿（除 Task 7 的回归测试还没写，其他不应被影响）

- [ ] **Step 5.7: Commit**

```bash
git add backtest/engine.py tests/integration/__init__.py tests/integration/test_engine_with_exits.py
git commit -m "feat(engine): replace hardcoded hold_days with ExitSignal list in step 4

- engine.run() 接受 exits: List[ExitSignal]，默认 [FixedHoldExit(hold_days=1)]
- 按列表顺序问每个 ExitSignal，先到者胜
- price_basis 路由价格（MVP 只用 next_open，未知值 fail-fast）
- ExitTracker 分支（simple_exit_mode=False）原封不动

向后兼容：exits=None 时行为等同旧 exit_hold_days=1
"
```

---

## Task 6: 改 `pipeline/runner.py` — CLI fallback

**Files:**
- Modify: `pipeline/runner.py`

**Why this task：** CLI `--hold-days` 参数需要转译成 `exits=[FixedHoldExit(hold_days=N)]` 喂给 engine。但如果 `cfg.exits` 已显式声明，则忽略 CLI 值。

- [ ] **Step 6.1: 定位 runner 中调用 engine.run() 的位置**

Run: `grep -n "engine.run\|exit_hold_days\|hold_days" pipeline/runner.py`
Expected: 看到 hold_days 透传给 engine 的位置（line 号根据实际而定）。

- [ ] **Step 6.2: 改 runner 决定 exits 的逻辑**

在 `pipeline/runner.py` 中，找到 backtest stage 的调用位置（通常在 stages.py 的 BacktestStage 里），改为：

```python
# 在调用 engine.run() 之前决定 exits
cfg = context["strategy_config"]
hold_days = kwargs.get("hold_days", 5)

if cfg.exits:
    active_exits = cfg.exits
    if hold_days != 5:
        print(f"[info] 策略 {cfg.key} 的 cfg.exits 已显式声明，忽略 --hold-days={hold_days}")
else:
    from signals.exit.fixed_hold import FixedHoldExit
    active_exits = [FixedHoldExit(hold_days=hold_days)]

# 然后传给 engine.run(exits=active_exits, ...)
```

⚠️ 实际改的位置可能在 `pipeline/stages.py:BacktestStage.run()` 而非 runner。先 grep 定位再改。

- [ ] **Step 6.3: 跑 smoke test**

Run: `python run/cli.py --strategy macd --stage backtest --hold-days 5 --max-stocks 30 2>&1 | tail -10`
Expected: 跑通到 backtest stage 完成，无异常。三段统计输出存在。

- [ ] **Step 6.4: Commit**

```bash
git add pipeline/runner.py pipeline/stages.py
git commit -m "feat(pipeline): wire CLI --hold-days as FixedHoldExit fallback

cfg.exits 显式声明时覆盖 CLI；未声明时 CLI hold_days 转为 [FixedHoldExit(N)]。
"
```

---

## Task 7: 回归测试（ep03/ep05/ep11 NAV diff ≤ 1e-6）

**Files:**
- Create: `tests/integration/test_regression_baseline.py`

**Why this task：** 确认改造后 ep01-11 NAV 序列与改造前一致（差值容差 1e-6）。是 MVP 的核心安全网。

- [ ] **Step 7.1: 写回归测试**

```python
# tests/integration/test_regression_baseline.py
"""回归测试：ep03/ep05/ep11 在新 engine 框架下 NAV 序列与改造前 baseline 一致。

改造前 baseline 由 scripts/export_baseline_nav.py 从 cards.html 嵌入的 nav_data_json 抽取。
精度：4 位小数（cards.html 嵌入格式所限），容差 1e-4。
"""
import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent.parent
FIXTURES_DIR = ROOT / "tests" / "fixtures" / "baseline_nav"

EPISODES = [
    ("macd", "ep03", "output/ep03-macd"),
    ("breakout", "ep05", "output/ep05-breakout"),
    ("rsi", "ep11", "output/ep11-rsi"),
]

TOLERANCE = 1e-4  # cards.html 嵌入精度为 round(., 4)，差值容差对齐


def load_baseline(key: str) -> list[float]:
    path = FIXTURES_DIR / f"{key}_baseline.json"
    return json.loads(path.read_text())["nav"]


def load_current_nav(output_dir: str) -> list[float]:
    """从当前 cards.html 抽取 NAV（改造后跑出来的）。"""
    import re
    cards = (ROOT / output_dir / "cards.html").read_text()
    m = re.search(r'const data\s*=\s*(\[[\d.,e\s\-]+\])', cards)
    return json.loads(m.group(1))


@pytest.mark.regression
@pytest.mark.parametrize("strategy_key,ep_key,output_dir", EPISODES)
def test_nav_baseline_match(strategy_key, ep_key, output_dir):
    """改造后跑出来的 NAV 必须与 baseline 一致。"""
    # 重跑 backtest（使用 --force 跳过缓存）
    result = subprocess.run(
        ["python", "run/cli.py", "--strategy", strategy_key,
         "--stage", "xiaohongshu", "--hold-days", "5", "--force"],
        cwd=ROOT, capture_output=True, text=True, timeout=600,
    )
    assert result.returncode == 0, f"cli.py 失败: {result.stderr}"

    baseline = load_baseline(ep_key)
    current = load_current_nav(output_dir)

    assert len(baseline) == len(current), (
        f"{ep_key}: NAV 长度变了 baseline={len(baseline)} vs current={len(current)}"
    )
    diffs = [abs(b - c) for b, c in zip(baseline, current)]
    max_diff = max(diffs)
    assert max_diff <= TOLERANCE, (
        f"{ep_key}: max NAV diff={max_diff} 超过容差 {TOLERANCE}"
    )
```

- [ ] **Step 7.2: 跑 ep03 回归测试**

Run: `pytest tests/integration/test_regression_baseline.py -v -k macd`
Expected: PASS (1 passed)
预计耗时：~3-5 分钟（数据加载 + 完整 backtest）。

- [ ] **Step 7.3: 跑 ep05 回归测试**

Run: `pytest tests/integration/test_regression_baseline.py -v -k breakout`
Expected: PASS

- [ ] **Step 7.4: 跑 ep11 回归测试**

Run: `pytest tests/integration/test_regression_baseline.py -v -k rsi`
Expected: PASS

- [ ] **Step 7.5: 跑全部回归测试**

Run: `pytest tests/integration/test_regression_baseline.py -v`
Expected: 3 passed

⚠️ **失败处理：** 任何一个 NAV diff 超过 1e-4 → 不能继续。回到 Task 5 检查 step 4 改造逻辑（最可能：closing_prices 写入条件 / today_row 字段读取 / next_day_open_fn 调用）。

- [ ] **Step 7.6: Commit**

```bash
git add tests/integration/test_regression_baseline.py
git commit -m "test: add regression test for ep03/ep05/ep11 NAV baseline

确认 engine step 4 改造后 NAV 与改造前一致（容差 1e-4，匹配 cards.html 嵌入精度）。
"
```

---

## Task 8: `strategy_registry.py` 加 exits 字段 + 删 engine_params_extra

**Files:**
- Modify: `run/strategy_registry.py`

- [ ] **Step 8.1: 加 exits 字段到 StrategyConfig**

定位 `run/strategy_registry.py` 中 `StrategyConfig` dataclass 末尾（约 line 83 附近 `multi_hold_days` 之后），加：

```python
    # ── 出场策略（按列表顺序问，先返回 True 者胜）─────────────────────────────
    # 留空 → 回退到 CLI --hold-days 自动生成 [FixedHoldExit(hold_days=N)]
    # 显式设 → 完全覆盖 CLI --hold-days
    # 详细 spec: docs/superpowers/specs/2026-05-11-exit-signal-mvp-design.md 第 7 节
    exits: list = field(default_factory=list)
```

- [ ] **Step 8.2: 删 engine_params_extra 字段**

删除 `run/strategy_registry.py` 中（约 line 54-57 区域）的：

```python
    # ── 引擎扩展参数（特殊执行模式，默认空dict=标准T+1开盘买卖）──────────────
    # 打板策略示例：{"use_signal_buy_price": True, "exit_at_close": True}
    engine_params_extra: dict = field(default_factory=dict)
```

整段连同注释删掉。

- [ ] **Step 8.3: 删 ep02-limitup 配置里的 engine_params_extra**

定位 `run/strategy_registry.py` 中 ep02-limitup 配置（约 line 194-198 区域），删除：

```python
            # 打板模式：T日涨停价买入，T+1收盘卖出
            engine_params_extra={
                "use_signal_buy_price": True,
                "exit_at_close":        True,
            },
```

整段删掉。打板模式在 V2 下本来就是 dead code（V2 不读这个字段），删除不影响行为（ep02 在 V2 下按标准 T+1 跑，与现状一致）。

- [ ] **Step 8.4: 删 _validate_registry 里的 engine_params_extra 校验**

定位 `run/strategy_registry.py` 中 `_validate_registry` 函数（约 line 631 起），删除：

```python
def _validate_registry(reg: dict[str, StrategyConfig]) -> None:
    """注册表一致性自检。在加载时运行，暴露最常见的配置错误。"""
    ep = {"use_signal_buy_price", "exit_at_close", "exit_at_high", "slippage_rate"}
    for key, cfg in reg.items():
        # 1. engine_params_extra 不能有拼写错误的键
        unknown = set(cfg.engine_params_extra) - ep
        if unknown:
            raise ValueError(f"策略 '{key}': engine_params_extra 含未知键 {unknown}")

        # 2. 打板模式必须同时设置 use_signal_buy_price + exit_at_close/exit_at_high
        is_daiban = cfg.engine_params_extra.get("use_signal_buy_price")
        has_exit  = cfg.engine_params_extra.get("exit_at_close") or cfg.engine_params_extra.get("exit_at_high")
        if is_daiban and not has_exit:
            raise ValueError(f"策略 '{key}': use_signal_buy_price=True 必须配合 exit_at_close 或 exit_at_high")
```

仅保留校验剩余的（post_title 长度 / issue_num 唯一）。

- [ ] **Step 8.5: 加 exits 字段的新校验**

在 `_validate_registry` 函数内（保留的部分之后）加：

```python
    # exits 字段校验
    from signals.exit.base import ExitSignal
    from signals.exit.fixed_hold import FixedHoldExit
    from signals.exit.signal_driven import SignalDrivenExit
    import warnings

    for key, cfg in reg.items():
        if not cfg.exits:
            continue
        for e in cfg.exits:
            if not isinstance(e, ExitSignal):
                raise ValueError(
                    f"策略 '{key}': exits 含非 ExitSignal 实例 {type(e).__name__}"
                )
        has_signal_exit = any(isinstance(e, SignalDrivenExit) for e in cfg.exits)
        has_fixed_hold  = any(isinstance(e, FixedHoldExit)    for e in cfg.exits)
        if has_signal_exit and not has_fixed_hold:
            warnings.warn(
                f"策略 '{key}': 仅 SignalDrivenExit 无 FixedHoldExit 兜底，"
                f"信号永不触发会导致永久持仓。建议添加 FixedHoldExit。"
            )
```

- [ ] **Step 8.6: 跑 registry 加载验证**

Run: `python -c "from run.strategy_registry import get_registry; reg = get_registry(); print('OK', len(reg), 'strategies')"`
Expected: `OK 11 strategies`（无异常，校验全过）

- [ ] **Step 8.7: 写 strategy_registry 单元测试**

```python
# tests/test_strategy_registry_exits.py
"""验证 StrategyConfig 的 exits 字段 + _validate_registry 行为。"""
import warnings

import pytest

from run.strategy_registry import StrategyConfig, _validate_registry
from signals.exit.fixed_hold import FixedHoldExit
from signals.exit.signal_driven import SignalDrivenExit
from signals.exit.base import ExitDecision, ExitSignal
from signals.macd_signal import MACDSignal


def _make_cfg(key="test", exits=None):
    """造一个最简 StrategyConfig 用于校验测试。"""
    return StrategyConfig(
        key=key,
        issue_num=99,
        signal_class=MACDSignal,
        cap_min_b=50.0, cap_max_b=500.0,
        signal_type="TEST",
        strategy_name="test",
        strategy_conditions="",
        passed=False,
        insight="",
        cover_description="",
        post_title="testpostsdftitlex2",  # 16字
        exits=exits or [],
    )


def test_empty_exits_passes():
    """exits 为空（CLI fallback）应通过校验。"""
    _validate_registry({"test": _make_cfg()})


def test_valid_exits_passes():
    """有效 ExitSignal 实例列表应通过。"""
    _validate_registry({
        "test": _make_cfg(exits=[
            SignalDrivenExit("dif_cross_below_dea"),
            FixedHoldExit(30),
        ])
    })


def test_non_exit_signal_in_list_raises():
    """exits 含非 ExitSignal 对象应 raise。"""
    with pytest.raises(ValueError, match="非 ExitSignal 实例"):
        _validate_registry({"test": _make_cfg(exits=["not_a_signal"])})


def test_signal_only_no_fixed_hold_warns():
    """仅 SignalDrivenExit 无兜底应 warning（不 raise）。"""
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        _validate_registry({
            "test": _make_cfg(exits=[SignalDrivenExit("dif_cross_below_dea")])
        })
        assert any("FixedHoldExit 兜底" in str(x.message) for x in w)
```

- [ ] **Step 8.8: 跑 registry 单元测试**

Run: `pytest tests/test_strategy_registry_exits.py -v`
Expected: 4 passed

- [ ] **Step 8.9: Commit**

```bash
git add run/strategy_registry.py tests/test_strategy_registry_exits.py
git commit -m "feat(registry): add exits field + drop engine_params_extra dead code

- StrategyConfig 新增 exits: list（默认空 → CLI fallback）
- 删除 engine_params_extra 字段（V2 不读，V1 已废弃）
- 删除 ep02-limitup 的 engine_params_extra 行（dead code）
- 删除 _validate_registry 中相关校验
- 加入 exits 类型校验 + SignalDrivenExit 无兜底 warning
"
```

---

## Task 9: 端到端 smoke test + 文档更新

**Files:**
- Modify: `CLAUDE.md`（指向新 spec）

- [ ] **Step 9.1: smoke test — ep03 跑完整 pipeline 不报错**

Run: `python run/cli.py --strategy macd --stage all --hold-days 5 --force 2>&1 | tail -20`
Expected: 跑通到 xiaohongshu stage 完成，5 张截图生成。wechat stage 报已知 KeyError 不影响（与 ep13 现状一致）。

- [ ] **Step 9.2: smoke test — 检查 ep03 NAV 与 baseline 一致**

Run: `pytest tests/integration/test_regression_baseline.py -v -k macd`
Expected: PASS

- [ ] **Step 9.3: 更新 CLAUDE.md 加 ExitSignal 指针**

定位 `CLAUDE.md` 的「关键文件指针」段，加入：

```markdown
| ExitSignal 出场判断器框架 | `signals/exit/`（基类 base.py + 子类 fixed_hold.py / signal_driven.py）|
| ExitSignal 设计 spec | `docs/superpowers/specs/2026-05-11-exit-signal-mvp-design.md` |
```

- [ ] **Step 9.4: 全套测试最后一次绿**

Run: `pytest tests/ -v`
Expected: 全绿（除已知的 ExitTracker 分钟级测试可能 skip，不影响）

- [ ] **Step 9.5: Commit**

```bash
git add CLAUDE.md
git commit -m "docs: add ExitSignal framework pointers to CLAUDE.md

ExitSignal MVP 完成。后续 ep14+ 用 SignalDrivenExit 死叉/反向因子离场。
"
```

---

## 收尾检查清单

- [ ] Task 1-9 全部 commit
- [ ] `pytest tests/ -v` 全绿
- [ ] `python run/cli.py --strategy macd --stage all --hold-days 5 --force` smoke test 通过
- [ ] `signals/exit/` 目录含 4 个 .py 文件（__init__, base, fixed_hold, signal_driven）
- [ ] `tests/fixtures/baseline_nav/` 含 3 个 baseline JSON
- [ ] `run/strategy_registry.py` 不再含 `engine_params_extra` 任何引用
- [ ] CLAUDE.md 关键文件指针已加入

## 后续工作（不在本 plan）

按 spec 第 11 节「未来路线」展开，每项独立 plan：
1. ATRStopExit（需 data stage 预计算 _atr_14）
2. TrailingStopExit（需 engine 维护 position.peak_price）
3. SameDayCloseExit + 重做 ep02-limitup
4. ep14 macd_divergence 用 SignalDrivenExit 死叉离场 + 写"出场说明"文案动态段
