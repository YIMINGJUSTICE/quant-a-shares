# ep14 MACD 背离策略 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 实施 ep14 macd_divergence 策略 — 底背离入场 / 顶背离或 30 日兜底出场,严格 fractal pivot 确认延迟避免 lookahead bias,DIF 阈值 0.05 过滤噪音。

**Architecture:** 数据阶段预计算 pivot+divergence 标识列(O(N) 单次扫描);新增 `MACDDivergenceSignal` 入场类(读 `_is_bullish_divergence`);扩展 `SignalDrivenExit` 增加 `bearish_divergence` check;`strategy_registry` 加 ep14 条目;`explainer_chart_type` 新增 `macd_divergence` 类型。

**Tech Stack:** Python 3.x · pandas · numpy · pytest · 现有 V2 pipeline · ExitSignal MVP framework

**Spec:** `docs/superpowers/specs/2026-05-15-ep14-macd-divergence-design.md`

---

## Task 0: Pre-change baseline freeze

> **理由:** 按 feedback_baseline_freeze_before_refactor 规则,改造前必须确认当前 engine 仍能复现 ep03/ep05/ep11 baseline(避免与"打着 ep14 名义实际改动了 ep03 NAV"混淆)。

**Files:**
- Read only: `tests/integration/test_regression_baseline.py`
- Read only: `tests/fixtures/baseline_nav/ep03_baseline.json` / `ep05_baseline.json` / `ep11_baseline.json`

- [ ] **Step 1: 跑回归测试确认 baseline 仍 PASS**

```bash
cd /Users/zhouyiming/PycharmProjects/quant-a-shares
source venv/bin/activate
pytest tests/integration/test_regression_baseline.py -v
```

Expected: 3 PASSED (ep03, ep05, ep11),max_diff ≤ 1e-4

- [ ] **Step 2: 如 FAIL,STOP 整个 plan,先调查 baseline 漂移原因。如 PASS,继续 Task 1。**

无 commit;Task 0 是 gate,不留产物。

---

## Task 1: data stage enrich 函数(TDD)

**Files:**
- Create: `pipeline/enrich_macd_divergence.py`
- Create: `tests/signals/test_macd_divergence_enrich.py`

### Step 1.1: 写失败的单元测试

- [ ] **Step 1.1.1: 创建测试文件**

```python
# tests/signals/test_macd_divergence_enrich.py
"""测试 _enrich_macd_divergence_columns 函数的 5 个不变量 + 完整链路."""
import numpy as np
import pandas as pd
import pytest

from pipeline.enrich_macd_divergence import enrich_macd_divergence


def _make_bars(code: str, close_arr: list, dif_arr: list = None) -> pd.DataFrame:
    """构造单股 daily_bars,日期从 2024-01-01 起递增。"""
    n = len(close_arr)
    dates = pd.date_range("2024-01-01", periods=n, freq="D").strftime("%Y-%m-%d")
    if dif_arr is None:
        dif_arr = [0.0] * n
    return pd.DataFrame({
        "code": [code] * n,
        "date": list(dates),
        "close": close_arr,
        "_dif": dif_arr,
    })


def test_pivot_confirmation_delay():
    """不变量 1: pivot_low 在 t+5 才被确认,t 当天不算."""
    # 构造一个明确的 pivot_low 在 index=10: 前5天高、后5天高
    close = [100, 99, 98, 97, 96, 95, 90, 95, 96, 97, 98, 99, 100, 101, 102, 103, 104, 105, 106, 107]
    #          0   1   2   3   4   5   6   7   8   9  10  11  12  13  14  15  16  17  18  19
    # pivot_low 在 index=6 (close=90),left=5 (1-5), right=5 (7-11)
    bars = _make_bars("A", close)
    out = enrich_macd_divergence(bars)
    # pivot_low_confirmed 应该在 index 6+5=11 才 True
    assert out["_is_pivot_low_confirmed"].iloc[6] == False, "pivot 本日不应被确认"
    assert out["_is_pivot_low_confirmed"].iloc[11] == True, "pivot t+5 应被确认"


def test_strict_uniqueness_excludes_plateau():
    """不变量 5: 重复值(平台型低点)不算 pivot."""
    # index=5 和 index=6 都是 90 (并列最低)
    close = [100, 99, 98, 97, 96, 90, 90, 95, 96, 97, 98, 99, 100]
    bars = _make_bars("A", close)
    out = enrich_macd_divergence(bars)
    # 两个 90 都不应被认成 pivot
    assert out["_is_pivot_low_confirmed"].sum() == 0


def test_dif_threshold_filter():
    """阈值: DIF 抬升 0.04 不算,0.06 算."""
    # 构造两个连续 pivot_low:
    # pivot1 在 index=6, pivot2 在 index=16
    close = [
        100, 99, 98, 97, 96, 95, 90, 95, 96, 97, 98,  # 0-10, pivot1 at 6 confirms at 11
        99, 98, 97, 96, 95, 89, 95, 96, 97, 98, 99,    # 11-21, pivot2 at 16 (close=89 < 90) confirms at 21
    ]
    # 测试1: DIF 抬升仅 0.04 → 不算 divergence
    dif_arr = [0.0] * len(close)
    dif_arr[6]  = -1.0
    dif_arr[16] = -0.96   # 抬升 0.04
    bars = _make_bars("A", close, dif_arr)
    out = enrich_macd_divergence(bars)
    assert out["_is_bullish_divergence"].iloc[21] == False, "DIF 抬升 0.04 应被阈值过滤"

    # 测试2: DIF 抬升 0.06 → 算 divergence
    dif_arr[16] = -0.94   # 抬升 0.06
    bars = _make_bars("A", close, dif_arr)
    out = enrich_macd_divergence(bars)
    assert out["_is_bullish_divergence"].iloc[21] == True, "DIF 抬升 0.06 应触发 divergence"


def test_first_pivot_no_prev():
    """第一个 pivot_low 的确认日 prev_* 列为 NaN,divergence False."""
    close = [100, 99, 98, 97, 96, 95, 90, 95, 96, 97, 98, 99, 100]
    bars = _make_bars("A", close)
    out = enrich_macd_divergence(bars)
    # pivot 在 index=6 确认日是 11
    assert pd.isna(out["_prev_pivot_low_close"].iloc[11]), "第一个 pivot 的 prev_close 应为 NaN"
    assert out["_is_bullish_divergence"].iloc[11] == False


def test_bullish_divergence_full_chain():
    """完整链路: 两个 pivot_low 满足 price 新低 + DIF 抬升 → bullish_divergence True."""
    close = [
        100, 99, 98, 97, 96, 95, 90, 95, 96, 97, 98,  # pivot1: index=6 close=90
        99, 98, 97, 96, 95, 89, 95, 96, 97, 98, 99,    # pivot2: index=16 close=89 (新低)
    ]
    dif_arr = [0.0] * len(close)
    dif_arr[6]  = -1.0
    dif_arr[16] = -0.5   # 抬升 0.5 (大于 0.05 阈值)
    bars = _make_bars("A", close, dif_arr)
    out = enrich_macd_divergence(bars)
    # pivot2 确认日是 index=21
    assert out["_is_bullish_divergence"].iloc[21] == True


def test_bearish_divergence_symmetric():
    """对称测试: 顶背离 (价格新高 + DIF 下降)."""
    close = [
        100, 101, 102, 103, 104, 105, 110, 105, 104, 103, 102,  # pivot_high at 6 (close=110)
        101, 102, 103, 104, 105, 111, 105, 104, 103, 102, 101,   # pivot_high at 16 (close=111, 新高)
    ]
    dif_arr = [0.0] * len(close)
    dif_arr[6]  = 1.0
    dif_arr[16] = 0.5   # 下降 0.5 (大于 0.05)
    bars = _make_bars("A", close, dif_arr)
    out = enrich_macd_divergence(bars)
    assert out["_is_bearish_divergence"].iloc[21] == True


def test_multi_stock_isolation():
    """多股票 groupby 隔离: 股 A 的 pivot 不污染股 B."""
    close_a = [100, 99, 98, 97, 96, 95, 90, 95, 96, 97, 98, 99]
    close_b = [50,  51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61]
    bars_a = _make_bars("A", close_a)
    bars_b = _make_bars("B", close_b)
    bars = pd.concat([bars_a, bars_b], ignore_index=True)
    out = enrich_macd_divergence(bars)
    # A 有 pivot,B 没有
    out_a = out[out["code"] == "A"].reset_index(drop=True)
    out_b = out[out["code"] == "B"].reset_index(drop=True)
    assert out_a["_is_pivot_low_confirmed"].sum() >= 1
    assert out_b["_is_pivot_low_confirmed"].sum() == 0


def test_short_series_no_pivot():
    """数据长度 < left+right+1 时,无 pivot."""
    close = [100, 99, 98]
    bars = _make_bars("A", close)
    out = enrich_macd_divergence(bars)
    assert out["_is_pivot_low_confirmed"].sum() == 0
    assert out["_is_bullish_divergence"].sum() == 0
```

- [ ] **Step 1.1.2: 运行测试,验证全部 FAIL(import 找不到模块)**

```bash
pytest tests/signals/test_macd_divergence_enrich.py -v
```

Expected: 8 ERRORs(`ModuleNotFoundError: pipeline.enrich_macd_divergence`)

### Step 1.2: 实现 enrich 函数

- [ ] **Step 1.2.1: 创建 `pipeline/enrich_macd_divergence.py`**

```python
# pipeline/enrich_macd_divergence.py
"""MACD 背离信号 data-stage 预计算.

向 daily_bars 注入:
  _is_pivot_low_confirmed   bool, 在 t+RIGHT 那天置 True
  _is_pivot_high_confirmed  bool, 同上
  _prev_pivot_low_close     上一个已确认 pivot_low 的 close (本日可见的)
  _prev_pivot_low_dif       上一个已确认 pivot_low 的 DIF
  _prev_pivot_high_close    上一个已确认 pivot_high 的 close
  _prev_pivot_high_dif      上一个已确认 pivot_high 的 DIF
  _is_bullish_divergence    bool, 三条件 AND
  _is_bearish_divergence    bool, 三条件 AND

参数:
  LEFT = RIGHT = 5    严格 fractal pivot
  DIF_MIN_SEP = 0.05  绝对值阈值

依赖列: code, date, close, _dif
"""
from __future__ import annotations

import numpy as np
import pandas as pd

LEFT = 5
RIGHT = 5
DIF_MIN_SEP = 0.05


def enrich_macd_divergence(daily_bars: pd.DataFrame) -> pd.DataFrame:
    """按股票 groupby 计算 pivot + divergence 标识列.

    Returns: daily_bars 副本,新增 8 列.
    """
    required_cols = {"code", "date", "close", "_dif"}
    missing = required_cols - set(daily_bars.columns)
    if missing:
        raise ValueError(f"enrich_macd_divergence: 缺少列 {missing}")

    out_frames = []
    for code, g in daily_bars.sort_values(["code", "date"]).groupby("code"):
        out_frames.append(_enrich_single(g.reset_index(drop=True)))
    return pd.concat(out_frames, ignore_index=True)


def _enrich_single(g: pd.DataFrame) -> pd.DataFrame:
    n = len(g)
    close = g["close"].to_numpy(dtype=float)
    dif = g["_dif"].to_numpy(dtype=float)

    is_pivot_low_raw = np.zeros(n, dtype=bool)
    is_pivot_high_raw = np.zeros(n, dtype=bool)

    for t in range(LEFT, n - RIGHT):
        window = close[t - LEFT : t + RIGHT + 1]
        # 严格小于左右窗口,且唯一(避免平台型低点)
        if close[t] == window.min() and (window == close[t]).sum() == 1:
            is_pivot_low_raw[t] = True
        if close[t] == window.max() and (window == close[t]).sum() == 1:
            is_pivot_high_raw[t] = True

    # 确认时间 = pivot 时间 + RIGHT
    is_pivot_low_confirmed = np.zeros(n, dtype=bool)
    is_pivot_high_confirmed = np.zeros(n, dtype=bool)
    if n > RIGHT:
        is_pivot_low_confirmed[RIGHT:] = is_pivot_low_raw[:-RIGHT]
        is_pivot_high_confirmed[RIGHT:] = is_pivot_high_raw[:-RIGHT]

    # 本日可见的"上一个已确认 pivot"指针(本次 pivot 未来在 t+1 起才能作为 prev)
    prev_low_close = np.full(n, np.nan)
    prev_low_dif = np.full(n, np.nan)
    prev_high_close = np.full(n, np.nan)
    prev_high_dif = np.full(n, np.nan)

    last_low_close = last_low_dif = np.nan
    last_high_close = last_high_dif = np.nan
    for t in range(n):
        prev_low_close[t] = last_low_close
        prev_low_dif[t] = last_low_dif
        prev_high_close[t] = last_high_close
        prev_high_dif[t] = last_high_dif
        if is_pivot_low_confirmed[t]:
            pivot_t = t - RIGHT
            last_low_close = close[pivot_t]
            last_low_dif = dif[pivot_t]
        if is_pivot_high_confirmed[t]:
            pivot_t = t - RIGHT
            last_high_close = close[pivot_t]
            last_high_dif = dif[pivot_t]

    # divergence
    is_bullish = np.zeros(n, dtype=bool)
    is_bearish = np.zeros(n, dtype=bool)
    for t in range(n):
        if is_pivot_low_confirmed[t]:
            pivot_t = t - RIGHT
            cur_close = close[pivot_t]
            cur_dif = dif[pivot_t]
            if (
                not np.isnan(prev_low_close[t])
                and not np.isnan(prev_low_dif[t])
                and cur_close < prev_low_close[t]
                and (cur_dif - prev_low_dif[t]) > DIF_MIN_SEP
            ):
                is_bullish[t] = True
        if is_pivot_high_confirmed[t]:
            pivot_t = t - RIGHT
            cur_close = close[pivot_t]
            cur_dif = dif[pivot_t]
            if (
                not np.isnan(prev_high_close[t])
                and not np.isnan(prev_high_dif[t])
                and cur_close > prev_high_close[t]
                and (prev_high_dif[t] - cur_dif) > DIF_MIN_SEP
            ):
                is_bearish[t] = True

    out = g.copy()
    out["_is_pivot_low_confirmed"] = is_pivot_low_confirmed
    out["_is_pivot_high_confirmed"] = is_pivot_high_confirmed
    out["_prev_pivot_low_close"] = prev_low_close
    out["_prev_pivot_low_dif"] = prev_low_dif
    out["_prev_pivot_high_close"] = prev_high_close
    out["_prev_pivot_high_dif"] = prev_high_dif
    out["_is_bullish_divergence"] = is_bullish
    out["_is_bearish_divergence"] = is_bearish
    return out
```

- [ ] **Step 1.2.2: 跑测试验证全部 PASS**

```bash
pytest tests/signals/test_macd_divergence_enrich.py -v
```

Expected: 8 passed

- [ ] **Step 1.2.3: commit**

```bash
git add pipeline/enrich_macd_divergence.py tests/signals/test_macd_divergence_enrich.py
git commit -m "feat(ep14): MACD 背离 pivot+divergence 预计算函数(含 5 不变量测试)

按 fractal pivot 5/5 + DIF 阈值 0.05 严格定义,避免 lookahead bias.
8 unit tests 覆盖确认延迟/严格唯一/阈值过滤/prev 指针/完整链路/多股隔离/边界.

Co-Authored-By: Claude Opus 4.7 <noreply@anthropic.com>"
```

---

## Task 2: 接入 run_strategy._load_data

**Files:**
- Modify: `run/run_strategy.py:191`(在 KDJ 分支前后加 macd_divergence 分支)

- [ ] **Step 2.1: 在 _load_data 加分支**

在 `run/run_strategy.py` 第 191 行(KDJ 预计算之前)插入:

```python
    # MACD 背离预计算(仅 macd_divergence 策略需要)
    if cfg.key == "macd_divergence":
        from pipeline.enrich_macd_divergence import enrich_macd_divergence
        daily_bars = enrich_macd_divergence(daily_bars)
```

- [ ] **Step 2.2: 验证不影响其他策略**

```bash
pytest tests/integration/test_regression_baseline.py -v
```

Expected: 3 PASSED(ep03/ep05/ep11 不动)

- [ ] **Step 2.3: commit**

```bash
git add run/run_strategy.py
git commit -m "feat(ep14): 接入 macd_divergence enrich 到 _load_data

仅 cfg.key == 'macd_divergence' 时调用,不影响其他策略.

Co-Authored-By: Claude Opus 4.7 <noreply@anthropic.com>"
```

---

## Task 3: MACDDivergenceSignal 类(TDD)

**Files:**
- Create: `signals/macd_divergence_signal.py`
- Create: `tests/signals/test_macd_divergence_signal.py`

### Step 3.1: 写失败的单元测试

- [ ] **Step 3.1.1: 创建测试文件**

```python
# tests/signals/test_macd_divergence_signal.py
"""测试 MACDDivergenceSignal.compute() 行为."""
from datetime import date
import pandas as pd
import pytest

from signals.macd_divergence_signal import MACDDivergenceSignal


def _bar_row(code, date_str, close=100.0, is_div=True, market_cap_b=100.0, pct_chg=2.0, status="1", st="0"):
    """构造单只票当日 daily_bars 行."""
    return {
        "code": code,
        "date": date_str,
        "close": close,
        "open": close,
        "amount": 1e8 * (market_cap_b / 100.0) * 0.05,
        "turn": 0.05,
        "tradestatus": status,
        "isST": st,
        "pctChg": pct_chg,
        "_dif": -0.5,
        "_is_bullish_divergence": is_div,
    }


def test_returns_results_on_divergence_day():
    """信号日有 bullish_divergence == True → 返回 SignalResult."""
    bars = pd.DataFrame([
        _bar_row("000001", "2024-06-15", is_div=True),
    ])
    sig = MACDDivergenceSignal()
    results = sig.compute(date(2024, 6, 15), bars)
    assert len(results) == 1
    assert results[0].code == "000001"
    assert results[0].signal_type == "MACD_DIV"


def test_empty_when_no_divergence():
    """当日无背离 → 返回空."""
    bars = pd.DataFrame([
        _bar_row("000001", "2024-06-15", is_div=False),
    ])
    sig = MACDDivergenceSignal()
    results = sig.compute(date(2024, 6, 15), bars)
    assert results == []


def test_filter_st():
    bars = pd.DataFrame([
        _bar_row("000001", "2024-06-15", st="1"),  # ST
    ])
    assert MACDDivergenceSignal().compute(date(2024, 6, 15), bars) == []


def test_filter_paused():
    bars = pd.DataFrame([
        _bar_row("000001", "2024-06-15", status="0"),  # 停牌
    ])
    assert MACDDivergenceSignal().compute(date(2024, 6, 15), bars) == []


def test_filter_limit():
    bars = pd.DataFrame([
        _bar_row("000001", "2024-06-15", pct_chg=9.6),  # 涨停
    ])
    assert MACDDivergenceSignal().compute(date(2024, 6, 15), bars) == []


def test_filter_market_cap_too_small():
    bars = pd.DataFrame([
        _bar_row("000001", "2024-06-15", market_cap_b=30.0),  # < 50亿
    ])
    assert MACDDivergenceSignal().compute(date(2024, 6, 15), bars) == []


def test_filter_market_cap_too_large():
    bars = pd.DataFrame([
        _bar_row("000001", "2024-06-15", market_cap_b=600.0),  # > 500亿
    ])
    assert MACDDivergenceSignal().compute(date(2024, 6, 15), bars) == []


def test_friday_skipped():
    """周五不开仓(同 MACDSignal 规则)."""
    # 2024-06-14 是周五
    bars = pd.DataFrame([
        _bar_row("000001", "2024-06-14", is_div=True),
    ])
    sig = MACDDivergenceSignal()
    results = sig.compute(date(2024, 6, 14), bars)
    assert results == []
```

- [ ] **Step 3.1.2: 跑测试验证 FAIL**

```bash
pytest tests/signals/test_macd_divergence_signal.py -v
```

Expected: 8 ERRORs(`ModuleNotFoundError: signals.macd_divergence_signal`)

### Step 3.2: 实现 MACDDivergenceSignal

- [ ] **Step 3.2.1: 创建 `signals/macd_divergence_signal.py`**

```python
# signals/macd_divergence_signal.py
"""MACDDivergenceSignal: MACD 底背离入场信号(ep14).

T 日 _is_bullish_divergence == True 的股票视为信号触发,T+1 开盘买入.

依赖 daily_bars 预计算列(由 pipeline.enrich_macd_divergence 注入):
  _is_bullish_divergence  bool

其他过滤完全沿用 MACDSignal:
  - 非周五(避免周末持仓)
  - 非ST、非停牌
  - 非涨跌停(|pctChg| < 9.5)
  - 市值 50–500 亿
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import List

import pandas as pd

from signals import SignalResult


@dataclass
class MACDDivergenceSignalResult(SignalResult):
    market_cap_b: float = 0.0
    dif: float = 0.0


class MACDDivergenceSignal:
    """MACD 底背离信号(无状态,可重复调用)."""

    MARKET_CAP_MIN_B = 50.0
    MARKET_CAP_MAX_B = 500.0
    SIGNAL_TYPE = "MACD_DIV"

    def compute(
        self,
        query_date: date,
        daily_bars: pd.DataFrame,
    ) -> List[MACDDivergenceSignalResult]:
        query_str = query_date.strftime("%Y-%m-%d")

        # 非周五
        if query_date.weekday() == 4:
            return []

        today = daily_bars[daily_bars["date"] == query_str].copy()
        if today.empty:
            return []

        # 基础过滤
        today = today[today["tradestatus"] == "1"]
        today = today[today["isST"] == "0"]
        if today.empty:
            return []

        # 涨跌停
        today = today[today["pctChg"] < 9.5]
        today = today[today["pctChg"] > -9.5]
        if today.empty:
            return []

        # 底背离当日
        if "_is_bullish_divergence" not in today.columns:
            return []
        today = today[today["_is_bullish_divergence"] == True]  # noqa: E712
        if today.empty:
            return []

        # 市值过滤
        today = today[today["turn"] > 0]
        today["market_cap_b"] = today["amount"] * 100 / today["turn"] / 1e8
        today = today[
            (today["market_cap_b"] >= self.MARKET_CAP_MIN_B)
            & (today["market_cap_b"] <= self.MARKET_CAP_MAX_B)
        ]
        if today.empty:
            return []

        return [
            MACDDivergenceSignalResult(
                code=row["code"],
                signal_type=self.SIGNAL_TYPE,
                score=float(row.get("_dif", 0.0)),
                query_date=query_date,
                market_cap_b=round(float(row["market_cap_b"]), 2),
                dif=round(float(row.get("_dif", 0.0)), 6),
            )
            for _, row in today.iterrows()
        ]
```

- [ ] **Step 3.2.2: 跑测试验证 PASS**

```bash
pytest tests/signals/test_macd_divergence_signal.py -v
```

Expected: 8 passed

- [ ] **Step 3.2.3: commit**

```bash
git add signals/macd_divergence_signal.py tests/signals/test_macd_divergence_signal.py
git commit -m "feat(ep14): MACDDivergenceSignal 入场信号类

读 _is_bullish_divergence 预计算列,沿用 MACDSignal 标准过滤(非ST/非停牌/非涨跌停/50-500亿).
8 unit tests 覆盖触发/无信号/过滤分支.

Co-Authored-By: Claude Opus 4.7 <noreply@anthropic.com>"
```

---

## Task 4: SignalDrivenExit 扩展 bearish_divergence(TDD)

**Files:**
- Modify: `signals/exit/signal_driven.py`
- Create: `tests/signals/test_exit_bearish_divergence.py`

### Step 4.1: 写失败的单元测试

- [ ] **Step 4.1.1: 创建测试文件**

```python
# tests/signals/test_exit_bearish_divergence.py
"""测试 SignalDrivenExit('bearish_divergence') 行为."""
import pandas as pd
import pytest

from signals.exit.signal_driven import SignalDrivenExit


class _FakePos:
    """ExitSignal 实际不读 pos,占位即可."""
    pass


def test_triggers_when_bearish_divergence_true():
    exit_ = SignalDrivenExit("bearish_divergence")
    row = pd.Series({"_is_bearish_divergence": True})
    decision = exit_.should_exit(_FakePos(), row)
    assert decision.should_exit == True
    assert decision.reason == "bearish_divergence"
    assert decision.price_basis == "next_open"


def test_no_trigger_when_false():
    exit_ = SignalDrivenExit("bearish_divergence")
    row = pd.Series({"_is_bearish_divergence": False})
    decision = exit_.should_exit(_FakePos(), row)
    assert decision.should_exit == False


def test_no_trigger_when_nan():
    exit_ = SignalDrivenExit("bearish_divergence")
    row = pd.Series({"_is_bearish_divergence": float("nan")})
    decision = exit_.should_exit(_FakePos(), row)
    assert decision.should_exit == False


def test_no_trigger_when_missing_column():
    exit_ = SignalDrivenExit("bearish_divergence")
    row = pd.Series({"close": 100.0})  # 没有 _is_bearish_divergence
    decision = exit_.should_exit(_FakePos(), row)
    assert decision.should_exit == False


def test_unknown_check_raises():
    with pytest.raises(ValueError, match="unknown check"):
        SignalDrivenExit("nonexistent_check")
```

- [ ] **Step 4.1.2: 跑测试,验证前 4 个 FAIL**

```bash
pytest tests/signals/test_exit_bearish_divergence.py -v
```

Expected: 4 FAILs(bearish_divergence 不在 SUPPORTED_CHECKS 中,构造失败)+ 1 PASS(unknown_check_raises 误中)

### Step 4.2: 扩展 SignalDrivenExit

- [ ] **Step 4.2.1: 读现有文件**

```bash
cat signals/exit/signal_driven.py
```

- [ ] **Step 4.2.2: 修改 `signals/exit/signal_driven.py`**

```python
# 1. SUPPORTED_CHECKS 加 "bearish_divergence":
SUPPORTED_CHECKS = {"dif_cross_below_dea", "bearish_divergence"}

# 2. should_exit() 加分支:
def should_exit(self, position, today_row) -> ExitDecision:
    if self.check == "dif_cross_below_dea":
        return self._check_dif_cross_below_dea(today_row)
    if self.check == "bearish_divergence":
        return self._check_bearish_divergence(today_row)
    return ExitDecision(False, "")

# 3. 新增 method:
def _check_bearish_divergence(self, today_row: pd.Series) -> ExitDecision:
    flag = today_row.get("_is_bearish_divergence")
    if pd.notna(flag) and bool(flag):
        return ExitDecision(True, "bearish_divergence", "next_open")
    return ExitDecision(False, "")
```

- [ ] **Step 4.2.3: 跑测试验证 PASS**

```bash
pytest tests/signals/test_exit_bearish_divergence.py -v
```

Expected: 5 passed

- [ ] **Step 4.2.4: 跑现有 ExitSignal 测试不破坏**

```bash
pytest tests/signals/test_exit_signal_driven.py tests/signals/test_exit_fixed_hold.py tests/integration/test_engine_with_exits.py -v
```

Expected: 全部 PASS(SUPPORTED_CHECKS 扩张不影响 dif_cross_below_dea check)

- [ ] **Step 4.2.5: commit**

```bash
git add signals/exit/signal_driven.py tests/signals/test_exit_bearish_divergence.py
git commit -m "feat(ep14): SignalDrivenExit 扩展 bearish_divergence check

加入 SUPPORTED_CHECKS,_check_bearish_divergence() 读 _is_bearish_divergence 预计算列,
NaN-safe,触发返回 price_basis='next_open' (T+1 卖).

Co-Authored-By: Claude Opus 4.7 <noreply@anthropic.com>"
```

---

## Task 5: strategy_registry 加 macd_divergence 条目

**Files:**
- Modify: `run/strategy_registry.py`

- [ ] **Step 5.1: 在 `_build_registry()` 添加 import**

在 `run/strategy_registry.py` 的 `_build_registry()` 函数顶部 imports 加:

```python
from signals.macd_divergence_signal import MACDDivergenceSignal
from signals.exit.signal_driven import SignalDrivenExit
from signals.exit.fixed_hold import FixedHoldExit
```

- [ ] **Step 5.2: 在 REGISTRY dict 末尾(macd_zeroline 之后)添加**

```python
"macd_divergence": StrategyConfig(
    key="macd_divergence",
    issue_num=14,
    signal_class=MACDDivergenceSignal,
    cap_min_b=MACDDivergenceSignal.MARKET_CAP_MIN_B,
    cap_max_b=MACDDivergenceSignal.MARKET_CAP_MAX_B,
    signal_type="MACD_DIV",
    strategy_name="MACD 底背离策略",
    strategy_conditions=(
        "底背离入场(价格创新低 + DIF 抬升 ≥ 0.05)· "
        "顶背离/30 日兜底出场 · 5/5 fractal pivot 确认 · 标准 12/26/9 · 市值 50-500 亿"
    ),
    passed=False,
    insight=(
        "<strong>底背离入场 + 顶背离出场,3 年实测怎么样?</strong>"
        "(待回测后填具体数字)"
    ),
    cover_description=(
        "教科书说 MACD 背离能预知反转。"
        "我用严格 pivot 确认 + 阈值过滤,把所有水分挤干——"
        "3 年 A 股,反着市场买,真的能"别墅靠大海"吗?"
    ),
    cover_hook_lines=[
        {"text": "MACD",          "accent": False, "sm": False},
        {"text": "反着买",         "accent": True,  "sm": False},
        {"text": "别墅靠大海?",   "accent": False, "sm": True},
    ],
    post_title="MACD反着买,别墅靠大海?",
    insight_title="背离能预知反转?<em>3 年实测...</em>",
    summary="(回测后填)",
    findings=[],
    nav_chart_subtitle="MACD 底背离 T+1买入 · 顶背离/30日兜底卖出",
    hashtags_extra=["#MACD", "#MACD背离", "#技术指标", "#A股回测"],
    explainer_title="什么是 MACD 背离?",
    explainer_body=(
        "MACD 背离指价格和 DIF 指标"说反话"。"
        "底背离: 价格创新低但 DIF 反而抬高(动能衰竭,可能反弹)。"
        "顶背离: 价格创新高但 DIF 反而走低(动能衰竭,可能回落)。"
        "教科书说它能"提前预知反转"——3 年 A 股全量数据,真的吗?"
    ),
    explainer_chart_type="macd_divergence",
    explainer_chart_label="示意图: 价格创新低,但 DIF 抬升 = 底背离",
    upcoming_1_name="MACD+KDJ 共振", upcoming_1_teaser="单指标失效,多指标组合呢?", upcoming_1_emoji="🔄",
    upcoming_2_name="死叉就跑", upcoming_2_teaser="不等顶背离,DIF 死叉就卖", upcoming_2_emoji="🚪",
    multi_hold_days=[10, 20, 30, 60],
    comparison_strategy_key="macd",
    comparison_label="ep03 普通金叉",
    exits=[
        SignalDrivenExit(check="bearish_divergence"),
        FixedHoldExit(hold_days=30),
    ],
),
```

- [ ] **Step 5.3: 验证 registry 加载 & 一致性自检通过**

```bash
python -c "from run.strategy_registry import get_strategy; cfg = get_strategy('macd_divergence'); print('key=', cfg.key, 'issue=', cfg.issue_num, 'exits=', len(cfg.exits))"
```

Expected: `key= macd_divergence issue= 14 exits= 2`

无 warnings(SignalDrivenExit 后跟 FixedHoldExit 兜底,通过 _validate_registry)

- [ ] **Step 5.4: commit**

```bash
git add run/strategy_registry.py
git commit -m "feat(ep14): strategy_registry 注册 macd_divergence

issue_num=14, exits=[SignalDrivenExit('bearish_divergence'), FixedHoldExit(30)],
multi_hold=[10,20,30,60], comparison=ep03.

Co-Authored-By: Claude Opus 4.7 <noreply@anthropic.com>"
```

---

## Task 6: explainer_chart_type "macd_divergence" 渲染

**Files:**
- Modify: `content/xiaohongshu/templates/explainer_card.html`

- [ ] **Step 6.1: 读现有 MACD chart 实现**

```bash
grep -n "buildMACDCharts\|function buildMACD" content/xiaohongshu/templates/explainer_card.html | head -10
```

记下 buildMACDCharts() 的 line 范围,后续在它下方加 buildMACDDivergenceCharts().

- [ ] **Step 6.2: 在 buildMACDZoneCharts 之后新增 buildMACDDivergenceCharts**

在 `content/xiaohongshu/templates/explainer_card.html` 中,找到 `buildMACDZoneCharts` 函数结尾,在它下面添加:

```javascript
function buildMACDDivergenceCharts() {
  // 价格示意: 两个低点,第二个更低(price 新低)
  const priceData = [110, 108, 106, 102, 98, 95, 90, 95, 98, 100, 99, 96, 92, 88, 85, 89, 92, 95, 97, 99];
  //                 0   1    2    3   4   5   6   7   8   9   10  11  12  13  14  15  16  17  18  19
  //                                       pivot1=6 (低=90)         pivot2=14 (低=85, 新低)
  // DIF 示意: pivot1 时 -1.0, pivot2 时 -0.5 (DIF 抬升,背离)
  const difData = [0.5, 0.2, -0.1, -0.4, -0.7, -0.9, -1.0, -0.85, -0.7, -0.55, -0.4, -0.35, -0.4, -0.45, -0.5, -0.3, -0.1, 0.1, 0.3, 0.5];

  const ctx1 = document.getElementById("chart1");
  const ctx2 = document.getElementById("chart2");
  if (!ctx1 || !ctx2) return;

  drawLineChart(ctx1, {
    title: "价格: 第二个低点更低",
    data: priceData,
    annotations: [
      { x: 6, label: "低1", color: "#FF9500" },
      { x: 14, label: "低2 ↓", color: "#FF3B30" },
    ],
  });
  drawLineChart(ctx2, {
    title: "DIF: 第二个低点反而抬升",
    data: difData,
    annotations: [
      { x: 6, label: "DIF1", color: "#FF9500" },
      { x: 14, label: "DIF2 ↑", color: "#34C759" },
    ],
  });
}
```

**注:** 上面的 `drawLineChart` API 假定与 `buildMACDCharts` 内部用的 helper 一致;实施时按 buildMACDCharts 的实际 chart.js 配置 1:1 复刻,只改数据/标注。如果发现 buildMACDCharts 用的是 `new Chart(ctx, {...})` 直接配置,**完全照搬 chart 配置 schema**,只改 data 字段。

- [ ] **Step 6.3: 路由 switch 加 case**

第 1207 行 switch 之前,在 `case "kdj":` 之前加:

```javascript
case "macd_divergence": buildMACDDivergenceCharts(); break;
```

- [ ] **Step 6.4: 视觉验证**

```bash
# 启动一个 quick smoke 生成 cards.html
# (Task 8 端到端会真正跑;这里先确认 template 渲染不报错)
python -c "
from content.xiaohongshu.cards import render_explainer_card
html = render_explainer_card(
    title='什么是 MACD 背离?',
    body='底背离示意.',
    explainer_chart_type='macd_divergence',
    explainer_chart_label='示意图',
)
with open('/tmp/ep14_explainer_test.html', 'w') as f:
    f.write(html)
print('rendered, open /tmp/ep14_explainer_test.html')
"
open /tmp/ep14_explainer_test.html
```

人工 visual check: chart_type macd_divergence 的两张图正确渲染,不 fallback 到 macd。

> **注:** 如果上述 render_explainer_card API 不存在,跳过 Step 6.4 单独验证,在 Task 8 端到端 smoke 中验证。

- [ ] **Step 6.5: commit**

```bash
git add content/xiaohongshu/templates/explainer_card.html
git commit -m "feat(ep14): explainer_card 新增 macd_divergence chart 类型

两轴示意: 价格创新低 + DIF 抬升,直观对应底背离定义.

Co-Authored-By: Claude Opus 4.7 <noreply@anthropic.com>"
```

---

## Task 7: 集成测试 smoke(TDD)

**Files:**
- Create: `tests/integration/test_engine_macd_divergence_smoke.py`

- [ ] **Step 7.1: 写测试**

```python
# tests/integration/test_engine_macd_divergence_smoke.py
"""ep14 集成 smoke: 合成 60 日 + 3 股数据,跑完整 engine,
至少 1 次入场 + 1 次出场(顶背离 OR 30 日兜底)."""
from datetime import date, timedelta
import pandas as pd
import pytest

from backtest.engine import BacktestEngine
from signals.macd_divergence_signal import MACDDivergenceSignal
from signals.exit.signal_driven import SignalDrivenExit
from signals.exit.fixed_hold import FixedHoldExit
from pipeline.enrich_macd_divergence import enrich_macd_divergence


def _synth_bars_with_divergence() -> pd.DataFrame:
    """构造 60 个交易日 3 股,股 A 含完整底背离链路."""
    rows = []
    base_date = date(2024, 1, 1)
    # 股 A: 两个 pivot_low (close=90 at day6, close=85 at day26),DIF 抬升
    close_a = [
        110, 108, 106, 102, 98, 95, 90, 95, 98, 100,    # 0-9 pivot1 at 6
        99, 96, 92, 88, 85, 89, 92, 95, 97, 99,         # 10-19  (这段不是 pivot2,继续往下)
        ## 上述长度不足,我们用更长序列实现
    ]
    # 简化: 用 80 天序列实现两个明显的 pivot_low + 1 个 pivot_high
    close_a = (
        list(range(110, 90, -1))    # 20 天: 110-91 (-1/天)
        + list(range(91, 100))       # 9 天: 91-99
        + list(range(99, 85, -1))    # 14 天: 99-86 (创新低 86)
        + list(range(86, 100))       # 14 天: 86-99
        + list(range(99, 130, 2))    # 16 天: 99-129 (pivot_high)
    )
    # 全 73 天,够 60 个交易日
    close_a = close_a[:73]
    dif_a = [0.0] * len(close_a)
    # 模拟 DIF: 跟随 close 但缓慢,在第二个低点时抬升
    for i in range(len(close_a)):
        dif_a[i] = (close_a[i] - 100) / 50  # 大致 -0.2~0.6
    # 故意把第二个低点时的 DIF 抬升(已 +0.5)
    # 不需要手工,只要 dif 序列与 close 不完全 1:1 即可,enrich 会判断
    # 这里简化: 强制 day 23 (close=86) 时 DIF = -0.3 (vs day 6 close=90 时 DIF -0.2,抬升 0.1)
    if len(dif_a) > 23:
        dif_a[23] = -0.3
    if len(dif_a) > 6:
        dif_a[6] = -1.0   # pivot1: DIF -1.0
        dif_a[23] = -0.5  # pivot2: DIF -0.5 抬升 0.5

    n = len(close_a)
    for i in range(n):
        d = base_date + timedelta(days=i)
        rows.append({
            "code": "000A", "date": d.strftime("%Y-%m-%d"),
            "open": close_a[i], "close": close_a[i],
            "high": close_a[i] + 1, "low": close_a[i] - 1,
            "amount": 1e9, "turn": 0.05,
            "tradestatus": "1", "isST": "0", "pctChg": 1.0,
            "_dif": dif_a[i], "_dea": dif_a[i] - 0.1,
            "_dif_prev": dif_a[i-1] if i > 0 else 0.0,
            "_dea_prev": dif_a[i-1] - 0.1 if i > 0 else -0.1,
        })

    bars = pd.DataFrame(rows)
    return bars


def test_engine_smoke_with_divergence_entry_and_exit():
    """合成数据跑完整 engine,验证 ≥1 入场 + ≥1 出场."""
    bars = _synth_bars_with_divergence()
    bars_enriched = enrich_macd_divergence(bars)

    # 确认有 bullish 信号
    assert bars_enriched["_is_bullish_divergence"].sum() >= 1, "合成数据应至少产生 1 个底背离"

    # 跑 engine (此处省略 engine wiring 细节,实施 task 时根据现有 smoke_test.py 复刻 wiring)
    # ...
    # assert len(trades) >= 1
    # assert any(t.sell_date is not None for t in trades)
```

> **注:** 实际 wiring 部分(把 enriched bars 接入 engine + signal_fn + exits)长且重复 `run/smoke_test.py` 已有模式,实施时按那个 smoke_test 复刻。该测试主要保证"链路通"。

- [ ] **Step 7.2: 跑测试,完善 wiring 直到 PASS**

```bash
pytest tests/integration/test_engine_macd_divergence_smoke.py -v
```

Expected: 1 passed

- [ ] **Step 7.3: commit**

```bash
git add tests/integration/test_engine_macd_divergence_smoke.py
git commit -m "test(ep14): 集成 smoke 验证 enrich+signal+exit 全链路

合成 60+ 日 3 股,确认底背离能触发入场,出场分支(顶背离 OR 30日兜底)能 fire.

Co-Authored-By: Claude Opus 4.7 <noreply@anthropic.com>"
```

---

## Task 8: 端到端 smoke run + 验证产物

**Files:** 无新建,仅运行 CLI + 检查 output

- [ ] **Step 8.1: 删旧 output(如有)**

```bash
rm -rf output/ep14-macd_divergence/
```

- [ ] **Step 8.2: 跑完整 pipeline**

```bash
source venv/bin/activate
python run/cli.py --strategy macd_divergence --stage all --hold-days 30 --force
```

Expected: 三段(train/val/test)各跑完,生成 `output/ep14-macd_divergence/cards.html` + `post.txt` + `cowork_brief.md`

- [ ] **Step 8.3: 统计三段交易数**

```bash
python -c "
import json
result = json.loads(open('output/ep14-macd_divergence/stage_data/path_stats.json').read())
for stage in ['train', 'val', 'test']:
    print(f'{stage}: trades={result[stage].get(\"total_trades\", \"?\")}')"
```

**验收标准:**
- 三段总交易数 ≥ 30(若 < 30,信号过于稀疏,需要在文案中明确"统计意义弱"。**不调整阈值救信号数**)
- 各段都有交易(否则 narrative 无法成立)

- [ ] **Step 8.4: 视觉检查 cards.html**

```bash
open output/ep14-macd_divergence/cards.html
```

人工 verify:
- 5 张卡片渲染完整(cover, insight, explainer, nav, disclaimer)
- explainer 用 macd_divergence chart(两轴示意)
- nav 卡有 ep03 普通金叉对照线(虚线)
- nav 卡有 multi_hold [10,20,30,60] 副图

- [ ] **Step 8.5: 不 commit**

Task 8 是验收 stage,只跑+查,output/ 产物视项目惯例可不入 git(由 strategy 跑 pipeline 即可重现)。如需 commit `cowork_brief.md`,在 Task 9 一起。

---

## Task 9: 回归 + 全套测试 + final commit

- [ ] **Step 9.1: ep03/ep05/ep11 回归不动**

```bash
pytest tests/integration/test_regression_baseline.py -v
```

Expected: 3 PASSED

- [ ] **Step 9.2: 全套测试 pass**

```bash
pytest tests/ -v --ignore=tests/integration/test_regression_baseline.py
```

如有 FAIL → 修复后重跑,不带 FAIL 进 main。

- [ ] **Step 9.3: 加跑回归测试一次**

```bash
pytest tests/integration/test_regression_baseline.py -v
```

确认 3 PASSED。

- [ ] **Step 9.4: 整理 cowork_brief.md(如生成)+ 最终 commit**

如果 pipeline 生成了 `output/ep14-macd_divergence/cowork_brief.md`,根据项目惯例(参考 ep13 提交记录)决定是否入 git。

```bash
git status
# 如需提交 brief:
git add output/ep14-macd_divergence/cowork_brief.md
git commit -m "feat(ep14): 跑通端到端 smoke,生成 cowork_brief

(三段交易数填具体).

Co-Authored-By: Claude Opus 4.7 <noreply@anthropic.com>"
```

---

## 验收清单(对应 spec § 14)

- [ ] tests/signals/test_macd_divergence_enrich.py(8 tests)PASS
- [ ] tests/signals/test_macd_divergence_signal.py(8 tests)PASS
- [ ] tests/signals/test_exit_bearish_divergence.py(5 tests)PASS
- [ ] tests/signals/test_exit_signal_driven.py / test_exit_fixed_hold.py 仍 PASS
- [ ] tests/integration/test_engine_with_exits.py 仍 PASS
- [ ] tests/integration/test_engine_macd_divergence_smoke.py PASS
- [ ] tests/integration/test_regression_baseline.py(ep03/ep05/ep11)PASS,max_diff ≤ 1e-4
- [ ] `python run/cli.py --strategy macd_divergence --stage all --hold-days 30 --force` 跑通
- [ ] `output/ep14-macd_divergence/cards.html` 5 卡渲染 + 含 ep03 对照线
- [ ] explainer chart 显示 macd_divergence 类型(非 fallback macd)
- [ ] 三段总交易数 ≥ 30
