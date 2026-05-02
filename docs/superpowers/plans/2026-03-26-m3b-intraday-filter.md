# M3b 盘面二次过滤 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 实现 `IntradayFilter` 类，在日线信号触发后基于14:45前的分钟数据进行盘面二次过滤。

**Architecture:** 无状态类，两个私有方法分别检查 A 组（分时量价）和 B 组（盘中形态）条件，全部满足才通过。`apply()` 批量处理 codes 列表，保持顺序不变。

**Tech Stack:** Python 3.10+, pandas, numpy, pytest

---

## 文件结构

| 操作 | 文件 | 职责 |
|------|------|------|
| 新建 | `signals/intraday_filter.py` | `IntradayFilter` 主类（`apply`, `_check_volume_vwap`, `_check_pattern`）|
| 新建 | `tests/signals/test_intraday_filter.py` | 14 个单元测试 + 集成测试（标 `@pytest.mark.integration`）|
| 修改（已存在） | `tests/signals/conftest.py` | 在文件末尾追加 `make_min1_bars` 和 `make_min5_bars` 辅助函数 |

---

## 数据约定（测试和实现均须遵守）

- `min1_bars` / `min5_bars`：长格式 DataFrame，`index` 为 `pd.Timestamp`（**bar 开始时间**）
- 列名：`code, open, high, low, close, volume（股）, money（元）`
- 1分钟bar时间范围（每日）：上午 09:30–11:29（120根），下午 13:00–14:44（105根），共 225 根
- 5分钟bar时间范围（每日）：上午 09:30–11:25（24根），下午 13:00–14:40（21根），共 45 根
- A1 窗口：`[09:30, 14:00)`（180根1分钟bar）
- A2 窗口：`[14:00, 14:30)`（30根1分钟bar）
- 评估截止：开始时间 ≤ 14:44（1分钟）/ ≤ 14:40（5分钟）

### 5分钟bar索引映射（关键参考）

```
索引  时间
0     09:30
1     09:35
...
23    11:25   ← 上午最后一根
24    13:00   ← 下午第一根
...
36    14:00   ← B2 检查起始（24 + 12 = 36）
37    14:05
38    14:10
...
44    14:40   ← 下午最后一根，B3 near[-1]
```

---

## Task 1：conftest 辅助函数 + 冒烟测试

**Files:**
- Modify: `tests/signals/conftest.py`
- Test: `tests/signals/test_intraday_filter.py`（仅冒烟测试）

- [ ] **Step 1: 在 conftest.py 末尾追加辅助函数**

```python
# --- 以下为 M3b IntradayFilter 测试辅助函数 ---
import datetime as dt
from datetime import date as date_type


def _make_min1_timestamps(d: date_type) -> List[pd.Timestamp]:
    """生成单日所有1分钟bar开始时间戳：上午09:30-11:29，下午13:00-14:44。"""
    result = []
    t = dt.datetime.combine(d, dt.time(9, 30))
    end_am = dt.datetime.combine(d, dt.time(11, 30))
    while t < end_am:
        result.append(pd.Timestamp(t))
        t += dt.timedelta(minutes=1)
    t = dt.datetime.combine(d, dt.time(13, 0))
    end_pm = dt.datetime.combine(d, dt.time(14, 45))
    while t < end_pm:
        result.append(pd.Timestamp(t))
        t += dt.timedelta(minutes=1)
    return result  # 225 根


def _make_min5_timestamps(d: date_type) -> List[pd.Timestamp]:
    """生成单日所有5分钟bar开始时间戳：上午09:30-11:25，下午13:00-14:40。"""
    result = []
    t = dt.datetime.combine(d, dt.time(9, 30))
    end_am = dt.datetime.combine(d, dt.time(11, 30))
    while t < end_am:
        result.append(pd.Timestamp(t))
        t += dt.timedelta(minutes=5)
    t = dt.datetime.combine(d, dt.time(13, 0))
    end_pm = dt.datetime.combine(d, dt.time(14, 45))
    while t < end_pm:
        result.append(pd.Timestamp(t))
        t += dt.timedelta(minutes=5)
    return result  # 45 根


def make_min1_bars(
    code: str,
    query_date: "date_type",
    n_hist_days: int = 5,
    today_morning_vol: float = 1000,
    today_afternoon_vol: float = 500,
    today_tail_vol: float = 200,
    hist_morning_vol: float = 1000,
    hist_afternoon_vol: float = 600,
    uniform_price: float = 100.0,
    open_price: Optional[float] = None,
    close_1444: Optional[float] = None,
) -> pd.DataFrame:
    """
    构造1分钟K线 DataFrame，用于 IntradayFilter 测试。

    index 为 pd.Timestamp（bar开始时间）。
    包含 query_date 当日 + 前 n_hist_days 个工作日，共 (n_hist_days+1)×225 行。

    量分配规则（每区间均匀分配到各bar）：
      A1 [09:30, 14:00) 共180根：today=today_morning_vol，hist=hist_morning_vol/日
      A2 [14:00, 14:30) 共30根：today=today_afternoon_vol，hist=hist_afternoon_vol/日
      尾部 [14:30, 14:44] 共15根：today=today_tail_vol，hist固定50股/根

    VWAP ≈ uniform_price（所有bar统一定价，14:44 bar的money也用uniform_price计算）。
    open_price：09:30 bar的open，默认=uniform_price。
    close_1444：14:44 bar的close，默认=uniform_price。
    """
    _open_price = open_price if open_price is not None else uniform_price
    _close_1444 = close_1444 if close_1444 is not None else uniform_price

    rows = []
    timestamps = []

    # 计算历史日期（query_date 前 n_hist_days 个工作日）
    if n_hist_days > 0:
        bdays = pd.bdate_range(end=query_date, periods=n_hist_days + 1, freq="B")
        hist_dates = [d.date() for d in bdays[:-1]]
    else:
        hist_dates = []

    for d in hist_dates:
        for ts in _make_min1_timestamps(d):
            t = ts.time()
            if dt.time(9, 30) <= t < dt.time(14, 0):
                vol = hist_morning_vol / 180
            elif dt.time(14, 0) <= t < dt.time(14, 30):
                vol = hist_afternoon_vol / 30
            else:
                vol = 50.0
            p = uniform_price
            rows.append({
                "code": code,
                "open": p, "high": p * 1.001, "low": p * 0.999,
                "close": p, "volume": vol, "money": vol * p,
            })
            timestamps.append(ts)

    # 当日
    for ts in _make_min1_timestamps(query_date):
        t = ts.time()
        if dt.time(9, 30) <= t < dt.time(14, 0):
            vol = today_morning_vol / 180
        elif dt.time(14, 0) <= t < dt.time(14, 30):
            vol = today_afternoon_vol / 30
        else:
            vol = today_tail_vol / 15

        p = uniform_price
        o = _open_price if t == dt.time(9, 30) else p
        c = _close_1444 if t == dt.time(14, 44) else p
        rows.append({
            "code": code,
            "open": o, "high": p * 1.001, "low": p * 0.999,
            "close": c, "volume": vol, "money": vol * p,
        })
        timestamps.append(ts)

    return pd.DataFrame(rows, index=pd.DatetimeIndex(timestamps))


def make_min5_bars(
    code: str,
    query_date: "date_type",
    closes: Optional[List[float]] = None,
    opens: Optional[List[float]] = None,
    day_low: Optional[float] = None,
    default_price: float = 100.0,
    volume_per_bar: float = 10_000,
) -> pd.DataFrame:
    """
    构造5分钟K线 DataFrame，用于 IntradayFilter 测试。

    closes: 45个bar的收盘价（索引0=09:30, 索引36=14:00, 索引44=14:40）。
    opens:  45个bar的开盘价，默认与closes相同（平盘bar，非阳线）。
    day_low: 若指定，将索引0（09:30 bar）的low设为此值，制造当日最低点。
    """
    ts_list = _make_min5_timestamps(query_date)
    n = len(ts_list)  # 45

    _closes = closes if closes is not None else [default_price] * n
    _opens = opens if opens is not None else list(_closes)

    rows = []
    for i, ts in enumerate(ts_list):
        c = _closes[i]
        o = _opens[i]
        lo = c * 0.995
        hi = c * 1.005
        if day_low is not None and i == 0:
            lo = day_low  # 在第一根bar注入最低点
        rows.append({
            "code": code,
            "open": o, "high": hi, "low": lo,
            "close": c, "volume": volume_per_bar,
            "money": volume_per_bar * c,
        })

    return pd.DataFrame(rows, index=pd.DatetimeIndex(ts_list))
```

- [ ] **Step 2: 新建 `tests/signals/test_intraday_filter.py`，写冒烟测试**

```python
# tests/signals/test_intraday_filter.py
import datetime as dt
from datetime import date
from typing import List

import pandas as pd
import pytest

from tests.signals.conftest import (
    make_min1_bars,
    make_min5_bars,
    _make_min5_timestamps,
)

QUERY_DATE = date(2024, 3, 15)
CODE = "000001.XSHE"


class TestHelpers:
    def test_make_min1_bars_row_count(self):
        """当日225根 + 历史5日各225根 = 1350行"""
        df = make_min1_bars(CODE, QUERY_DATE)
        assert len(df) == 225 * 6

    def test_make_min1_bars_columns(self):
        df = make_min1_bars(CODE, QUERY_DATE)
        for col in ("code", "open", "high", "low", "close", "volume", "money"):
            assert col in df.columns

    def test_make_min1_bars_zero_hist(self):
        """n_hist_days=0 时只有当日225行"""
        df = make_min1_bars(CODE, QUERY_DATE, n_hist_days=0)
        assert len(df) == 225

    def test_make_min5_bars_row_count(self):
        """45根5分钟bar"""
        df = make_min5_bars(CODE, QUERY_DATE)
        assert len(df) == 45

    def test_make_min5_bars_day_low_injected(self):
        """day_low 注入到索引0 bar的low"""
        df = make_min5_bars(CODE, QUERY_DATE, day_low=95.0)
        assert df.iloc[0]["low"] == 95.0
        assert df["low"].min() == 95.0

    def test_min5_index_36_is_1400(self):
        """5分钟bar索引36对应14:00"""
        ts_list = _make_min5_timestamps(QUERY_DATE)
        assert ts_list[36].time() == dt.time(14, 0)
        assert ts_list[44].time() == dt.time(14, 40)
```

- [ ] **Step 3: 运行冒烟测试**

```bash
cd /Users/zhouyiming/PycharmProjects/quant-a-shares
source bin/activate
pytest tests/signals/test_intraday_filter.py::TestHelpers -v
```

预期：6 tests PASSED

- [ ] **Step 4: commit**

```bash
git add tests/signals/conftest.py tests/signals/test_intraday_filter.py
git commit -m "test: add min1/min5 bar helpers and smoke tests for M3b"
```

---

## Task 2：`IntradayFilter` 骨架 + `_check_volume_vwap`（A 组）

**Files:**
- Create: `signals/intraday_filter.py`（骨架 + `_check_volume_vwap`，`_check_pattern` 先留桩）
- Test: `tests/signals/test_intraday_filter.py`（A 组测试类）

- [ ] **Step 1: 写 A 组测试（先写，让它们 FAIL）**

追加到 `tests/signals/test_intraday_filter.py`：

```python
from signals.intraday_filter import IntradayFilter


class TestCheckVolumeVwap:
    """A 组：分时量价三个条件（A1/A2/A3）单元测试"""

    def _build(
        self,
        today_morning_vol=500,
        today_afternoon_vol=300,
        hist_morning_vol=1000,
        hist_afternoon_vol=600,
        uniform_price=100.0,
        close_1444=None,
        n_hist_days=5,
    ):
        """构造 (IntradayFilter, m1_today, m1_hist, vwap, current_price)"""
        df = make_min1_bars(
            CODE, QUERY_DATE,
            n_hist_days=n_hist_days,
            today_morning_vol=today_morning_vol,
            today_afternoon_vol=today_afternoon_vol,
            hist_morning_vol=hist_morning_vol,
            hist_afternoon_vol=hist_afternoon_vol,
            uniform_price=uniform_price,
            close_1444=close_1444,
        )
        day_start = pd.Timestamp(QUERY_DATE)
        day_end = day_start + pd.Timedelta(days=1)
        code_bars = df[df["code"] == CODE]
        m1_today = code_bars[(code_bars.index >= day_start) & (code_bars.index < day_end)]
        m1_hist = code_bars[code_bars.index < day_start]
        vwap = m1_today["money"].sum() / m1_today["volume"].sum()
        current_price = float(m1_today[m1_today.index.time == dt.time(14, 44)].iloc[-1]["close"])
        return IntradayFilter(), m1_today, m1_hist, vwap, current_price

    def test_a1_fails_morning_vol_exceeds_threshold(self):
        """A1: 今日上午量 >= 均量×1.1 → False"""
        f, today, hist, vwap, cp = self._build(
            today_morning_vol=1200,  # 1200 >= 1000×1.1=1100
            hist_morning_vol=1000,
        )
        assert f._check_volume_vwap(today, hist, vwap, cp) is False

    def test_a1_passes_at_boundary(self):
        """A1: 今日上午量 = 均量×1.1-1（严格小于）→ A1 通过"""
        f, today, hist, vwap, cp = self._build(
            today_morning_vol=1099,       # < 1000×1.1=1100
            today_afternoon_vol=300,      # < 600×0.8=480 → A2 通过
            hist_morning_vol=1000,
            hist_afternoon_vol=600,
            close_1444=100.5,             # > 100×0.995=99.5 → A3 通过
        )
        assert f._check_volume_vwap(today, hist, vwap, cp) is True

    def test_a2_fails_afternoon_vol_not_shrinking(self):
        """A2: 今日午后量 >= 均量×0.8 → False"""
        f, today, hist, vwap, cp = self._build(
            today_morning_vol=500,        # A1 通过
            today_afternoon_vol=600,      # 600 >= 600×0.8=480
            hist_afternoon_vol=600,
        )
        assert f._check_volume_vwap(today, hist, vwap, cp) is False

    def test_a3_fails_price_below_vwap_threshold(self):
        """A3: current_price < VWAP×0.995 → False"""
        # uniform_price=100 → VWAP≈100；close_1444=99.4 < 100×0.995=99.5
        f, today, hist, vwap, cp = self._build(
            today_morning_vol=500,
            today_afternoon_vol=300,
            close_1444=99.4,
        )
        assert f._check_volume_vwap(today, hist, vwap, cp) is False

    def test_a3_passes_price_above_vwap(self):
        """A3: current_price >= VWAP×0.995 → A3 通过"""
        f, today, hist, vwap, cp = self._build(
            today_morning_vol=500,
            today_afternoon_vol=300,
            close_1444=100.5,  # > 100×0.995=99.5
        )
        assert f._check_volume_vwap(today, hist, vwap, cp) is True

    def test_a1_a2_pass_when_no_history(self):
        """历史数据0天: A1/A2 均视为满足，不过滤"""
        f, today, hist, vwap, cp = self._build(
            today_morning_vol=9999,   # 若有均量会失败
            today_afternoon_vol=9999,
            n_hist_days=0,
            close_1444=100.5,         # A3 通过
        )
        assert f._check_volume_vwap(today, hist, vwap, cp) is True
```

- [ ] **Step 2: 运行确认 FAIL（ImportError）**

```bash
pytest tests/signals/test_intraday_filter.py::TestCheckVolumeVwap -v
```

预期：FAIL（`ImportError`）

- [ ] **Step 3: 创建 `signals/intraday_filter.py`**

实现 `_check_volume_vwap` + `_check_pattern` 桩（始终返回 True）：

```python
# signals/intraday_filter.py
import datetime as dt
from datetime import date
from typing import List

import numpy as np
import pandas as pd


class IntradayFilter:
    """
    盘面二次过滤器：在日线信号触发后，基于14:45前的分钟数据
    判断是否满足买入条件。无状态，可多次调用。
    """

    def apply(
        self,
        codes: List[str],
        query_date: date,
        min1_bars: pd.DataFrame,
        min5_bars: pd.DataFrame,
        prev_close: pd.Series,
    ) -> List[str]:
        """
        批量过滤：返回通过盘面条件的 code 列表（顺序与输入 codes 一致）。
        """
        result = []
        day_start = pd.Timestamp(query_date)
        day_end = day_start + pd.Timedelta(days=1)

        for code in codes:
            code_m1 = min1_bars[min1_bars["code"] == code]
            m1_today = code_m1[
                (code_m1.index >= day_start) &
                (code_m1.index < day_end) &
                (code_m1.index.time <= dt.time(14, 44))
            ]
            m1_hist = code_m1[code_m1.index < day_start]

            code_m5 = min5_bars[min5_bars["code"] == code]
            m5_today = code_m5[
                (code_m5.index >= day_start) &
                (code_m5.index < day_end) &
                (code_m5.index.time <= dt.time(14, 40))
            ]

            # 14:44 bar close → current_price
            bars_1444 = m1_today[m1_today.index.time == dt.time(14, 44)]
            if bars_1444.empty:
                continue
            current_price = float(bars_1444.iloc[-1]["close"])

            # 09:30 bar open → open_price
            bars_0930 = m1_today[m1_today.index.time == dt.time(9, 30)]
            if bars_0930.empty:
                continue
            open_price = float(bars_0930.iloc[0]["open"])

            # VWAP = 累计成交额 / 累计成交量
            total_volume = m1_today["volume"].sum()
            total_money = m1_today["money"].sum()
            if total_volume == 0:
                continue
            vwap = total_money / total_volume

            if not self._check_volume_vwap(m1_today, m1_hist, vwap, current_price):
                continue
            if not self._check_pattern(m5_today, vwap, prev_close.get(code, 0.0), open_price, current_price):
                continue

            result.append(code)

        return result

    def _check_volume_vwap(
        self,
        m1_today: pd.DataFrame,
        m1_hist: pd.DataFrame,
        vwap: float,
        current_price: float,
    ) -> bool:
        """A 组：分时量价三个条件（A1 + A2 + A3 全部满足）。"""

        def _hist_avg(hist_df: pd.DataFrame, t_start: dt.time, t_end: dt.time) -> float:
            """计算历史各日时间窗口内的平均成交量。无历史数据返回 0.0。"""
            if hist_df.empty:
                return 0.0
            dates = pd.DatetimeIndex(hist_df.index).normalize().unique()
            day_vols = []
            for d in dates:
                day_mask = hist_df.index.normalize() == d
                window = hist_df[
                    day_mask &
                    (hist_df.index.time >= t_start) &
                    (hist_df.index.time < t_end)
                ]
                day_vols.append(window["volume"].sum())
            return float(np.mean(day_vols)) if day_vols else 0.0

        # A1：[09:30, 14:00) 今日量 < 均量×1.1
        today_morning_vol = m1_today[
            (m1_today.index.time >= dt.time(9, 30)) &
            (m1_today.index.time < dt.time(14, 0))
        ]["volume"].sum()
        hist_morning_avg = _hist_avg(m1_hist, dt.time(9, 30), dt.time(14, 0))
        if hist_morning_avg > 0 and today_morning_vol >= hist_morning_avg * 1.1:
            return False

        # A2：[14:00, 14:30) 今日量 < 均量×0.8
        today_afternoon_vol = m1_today[
            (m1_today.index.time >= dt.time(14, 0)) &
            (m1_today.index.time < dt.time(14, 30))
        ]["volume"].sum()
        hist_afternoon_avg = _hist_avg(m1_hist, dt.time(14, 0), dt.time(14, 30))
        if hist_afternoon_avg > 0 and today_afternoon_vol >= hist_afternoon_avg * 0.8:
            return False

        # A3：current_price >= VWAP × 0.995
        if current_price < vwap * 0.995:
            return False

        return True

    def _check_pattern(
        self,
        m5_today: pd.DataFrame,
        vwap: float,
        prev_close_price: float,
        open_price: float,
        current_price: float,
    ) -> bool:
        """B 组：盘中形态四个条件（B1 + B2 + B3 + B4 全部满足）。桩实现，Task 3 完善。"""
        return True  # 桩：Task 3 实现
```

- [ ] **Step 4: 运行 A 组测试**

```bash
pytest tests/signals/test_intraday_filter.py::TestCheckVolumeVwap -v
```

预期：6 tests PASSED

- [ ] **Step 5: commit**

```bash
git add signals/intraday_filter.py tests/signals/test_intraday_filter.py
git commit -m "feat: implement IntradayFilter skeleton and _check_volume_vwap (A-group)"
```

---

## Task 3：`_check_pattern`（B 组条件）

**Files:**
- Modify: `signals/intraday_filter.py`（将 `_check_pattern` 桩替换为完整实现）
- Test: `tests/signals/test_intraday_filter.py`（B 组测试类）

### 关键数据约定（B 组测试数据设计）

为确保 B2 阳线测试通过，测试数据须满足：**阳线 bar 的 close 必须严格大于其 MA5**。

推荐写法：将索引37（14:05）设为 `close=101.0`，周边bars为 `100.0`，则：
- MA5 = mean(closes[33:38]) = mean([100.0, 100.0, 100.0, 100.0, 101.0]) = 100.2
- close=101.0 > 100.2 ✓

- [ ] **Step 1: 写 B 组测试（先写，让它们 FAIL）**

追加到 `tests/signals/test_intraday_filter.py`：

```python
class TestCheckPattern:
    """B 组：盘中形态四个条件（B1/B2/B3/B4）单元测试"""

    VWAP = 100.0
    PREV_CLOSE = 99.0
    OPEN_PRICE = 99.5
    CURRENT_PRICE = 101.0  # 对应 closes[44]=101.0

    def _make_passing_closes(self) -> List[float]:
        """
        构造 B 组全部满足的 closes（45个值）。
        - 索引37（14:05）close=101.0，周边100.0 → MA5=100.2，101.0>100.2 → B2 阳线通过
        - 索引42/43/44 递增（无连跌）→ B3 通过
        - day_low 由测试传入（98.0），(101.0-98)/98≈3.1% > 0.3% → B1 通过
        """
        closes = [100.0] * 45
        closes[37] = 101.0  # 14:05 bar 的 close 明确高于 MA5
        closes[42] = 100.3
        closes[43] = 100.5
        closes[44] = 101.0  # current_price = CURRENT_PRICE
        return closes

    def _make_passing_opens(self, closes: List[float]) -> List[float]:
        """对应的 opens：索引37 设为 99.0（阳线：open < close=101.0）"""
        opens = list(closes)
        opens[37] = 99.0
        return opens

    def test_b1_fails_rebound_insufficient(self):
        """B1: 从最低点反弹 ≤ 0.3% → False"""
        # current_price=101.0，day_low=100.9 → 反弹=(101.0-100.9)/100.9≈0.1%
        closes = self._make_passing_closes()
        opens = self._make_passing_opens(closes)
        df = make_min5_bars(CODE, QUERY_DATE, closes=closes, opens=opens, day_low=100.9)
        f = IntradayFilter()
        assert f._check_pattern(df, self.VWAP, self.PREV_CLOSE, self.OPEN_PRICE, self.CURRENT_PRICE) is False

    def test_b2_fails_no_bullish_above_ma(self):
        """B2: 14:00后无阳线（所有bar close=open）→ False"""
        closes = [100.0] * 45
        # 全部平盘（close==open），B2 无阳线
        df = make_min5_bars(CODE, QUERY_DATE, closes=closes, day_low=98.0)
        f = IntradayFilter()
        # B1: (101.0-98)/98≈3.1%>0.3% 通过；B2 失败
        assert f._check_pattern(df, self.VWAP, self.PREV_CLOSE, self.OPEN_PRICE, self.CURRENT_PRICE) is False

    def test_b2_passes_with_fewer_than_5_bars_for_ma(self):
        """B2 均线可用bar < 5根: 用实际根数均值，仍能正确判断"""
        # 构造只有2根bar：14:00(close=101.0,open=99.0) 和 14:05(close=102.0,open=100.5)
        # 14:05 bar_pos=1：MA=mean([101.0,102.0])=101.5，102.0>101.5 → B2 通过
        # B3: 2根<3 → 视为满足；B4: 102.0>prev_close=99.0 → 通过
        ts1 = pd.Timestamp(dt.datetime.combine(QUERY_DATE, dt.time(14, 0)))
        ts2 = pd.Timestamp(dt.datetime.combine(QUERY_DATE, dt.time(14, 5)))
        short_df = pd.DataFrame([
            {"code": CODE, "open": 99.0, "high": 102.0, "low": 98.0, "close": 101.0,
             "volume": 1000, "money": 101_000.0},
            {"code": CODE, "open": 100.5, "high": 103.0, "low": 100.0, "close": 102.0,
             "volume": 1000, "money": 102_000.0},
        ], index=pd.DatetimeIndex([ts1, ts2]))
        f = IntradayFilter()
        result = f._check_pattern(short_df, self.VWAP, self.PREV_CLOSE, self.OPEN_PRICE, 102.0)
        assert result is True  # MA用实际2根均值，结果正确，不崩溃

    def test_b3_fails_consecutive_decline(self):
        """B3: 近3根有两连跌 → False"""
        closes = self._make_passing_closes()
        opens = self._make_passing_opens(closes)
        # 最后3根强制下跌：100.5 → 100.2 → 99.8
        closes[42] = 100.5
        closes[43] = 100.2
        closes[44] = 99.8   # current_price 对应此值
        df = make_min5_bars(CODE, QUERY_DATE, closes=closes, opens=opens, day_low=98.0)
        f = IntradayFilter()
        # B1: (99.8-98)/98≈1.8%>0.3% 通过；B2: 索引37阳线(close=101.0>MA=100.2) 通过；B3 失败
        assert f._check_pattern(df, self.VWAP, self.PREV_CLOSE, self.OPEN_PRICE, 99.8) is False

    def test_b3_passes_when_fewer_than_3_bars(self):
        """B3: 可用bar < 3根 → 视为满足"""
        # 见 test_b2_passes_with_fewer_than_5_bars_for_ma（同为2根bar）
        # 已在该测试中验证：result is True（B3 <3根视为满足）
        ts1 = pd.Timestamp(dt.datetime.combine(QUERY_DATE, dt.time(14, 0)))
        ts2 = pd.Timestamp(dt.datetime.combine(QUERY_DATE, dt.time(14, 5)))
        short_df = pd.DataFrame([
            {"code": CODE, "open": 99.0, "high": 102.0, "low": 98.0, "close": 101.0,
             "volume": 1000, "money": 101_000.0},
            {"code": CODE, "open": 100.5, "high": 103.0, "low": 100.0, "close": 102.0,
             "volume": 1000, "money": 102_000.0},
        ], index=pd.DatetimeIndex([ts1, ts2]))
        f = IntradayFilter()
        result = f._check_pattern(short_df, self.VWAP, self.PREV_CLOSE, self.OPEN_PRICE, 102.0)
        assert result is True  # 2根bar < 3，B3 视为满足

    def test_b4_fails_price_below_all_supports(self):
        """B4: current_price 低于 prev_close、VWAP 和 open_price 全部三个 → False"""
        closes = self._make_passing_closes()
        opens = self._make_passing_opens(closes)
        df = make_min5_bars(CODE, QUERY_DATE, closes=closes, opens=opens, day_low=95.0)
        f = IntradayFilter()
        # current_price=97.0 < prev_close=99.0，< vwap=100.0，< open_price=99.5 → B4 失败
        # B1: (97.0-95.0)/95.0≈2.1%>0.3% 通过；B2: 索引37阳线通过；B3通过
        assert f._check_pattern(df, vwap=100.0, prev_close_price=99.0, open_price=99.5, current_price=97.0) is False

    def test_b_all_pass(self):
        """B 组全部满足 → True"""
        closes = self._make_passing_closes()
        opens = self._make_passing_opens(closes)
        df = make_min5_bars(CODE, QUERY_DATE, closes=closes, opens=opens, day_low=98.0)
        f = IntradayFilter()
        # B1: (101.0-98)/98≈3.1%>0.3% ✓
        # B2: 索引37 close=101.0>open=99.0（阳线），MA5=100.2，101.0>100.2 ✓
        # B3: closes[42..44]=[100.3,100.5,101.0]，无连跌 ✓
        # B4: 101.0>prev_close=99.0 ✓
        assert f._check_pattern(df, self.VWAP, self.PREV_CLOSE, self.OPEN_PRICE, self.CURRENT_PRICE) is True
```

- [ ] **Step 2: 运行确认 B 组测试 FAIL（`_check_pattern` 为桩，始终返回 True）**

```bash
pytest tests/signals/test_intraday_filter.py::TestCheckPattern -v
```

预期：至少 `test_b1_fails_*`, `test_b2_fails_*`, `test_b3_fails_*`, `test_b4_fails_*` 为 FAIL

- [ ] **Step 3: 将 `_check_pattern` 桩替换为完整实现**

替换 `signals/intraday_filter.py` 中的 `_check_pattern` 方法：

```python
    def _check_pattern(
        self,
        m5_today: pd.DataFrame,
        vwap: float,
        prev_close_price: float,
        open_price: float,
        current_price: float,
    ) -> bool:
        """B 组：盘中形态四个条件（B1 + B2 + B3 + B4 全部满足）。"""
        if m5_today.empty:
            return False

        # B1：从最低点有效反弹 > 0.3%
        day_low = m5_today["low"].min()
        if (current_price - day_low) / day_low <= 0.003:
            return False

        # B2：14:00后至少一根阳线的 close > 该bar的5分钟均线
        pm_bars = m5_today[m5_today.index.time >= dt.time(14, 0)]
        if pm_bars.empty:
            return False

        all_closes = m5_today["close"].values
        found = False
        for pm_i in range(len(pm_bars)):
            bar = pm_bars.iloc[pm_i]
            if bar["close"] <= bar["open"]:  # 非阳线
                continue
            # 在全量 m5_today 中定位该bar（用 get_indexer 避免重复索引歧义）
            positions = m5_today.index.get_indexer([pm_bars.index[pm_i]])
            bar_pos = int(positions[0])
            start = max(0, bar_pos - 4)
            ma5 = float(np.mean(all_closes[start: bar_pos + 1]))
            if bar["close"] > ma5:
                found = True
                break
        if not found:
            return False

        # B3：近3根5分钟K线无两连跌
        last_3 = m5_today.tail(3)
        if len(last_3) >= 3:
            c = last_3["close"].values
            if c[1] < c[0] and c[2] < c[1]:
                return False

        # B4：current_price 高于三个支撑位中任意一个
        if (current_price <= prev_close_price and
                current_price <= vwap and
                current_price <= open_price):
            return False

        return True
```

- [ ] **Step 4: 运行 B 组测试**

```bash
pytest tests/signals/test_intraday_filter.py::TestCheckPattern -v
```

预期：7 tests PASSED

- [ ] **Step 5: 运行所有信号测试**

```bash
pytest tests/signals/ -v
```

预期：全部 PASSED

- [ ] **Step 6: commit**

```bash
git add signals/intraday_filter.py tests/signals/test_intraday_filter.py
git commit -m "feat: implement _check_pattern (B-group) with full unit tests"
```

---

## Task 4：`apply()` 全流程测试

**Files:**
- Test: `tests/signals/test_intraday_filter.py`（全流程测试类）

- [ ] **Step 1: 写全流程测试**

追加到 `tests/signals/test_intraday_filter.py`：

```python
class TestApply:
    """apply() 端到端批量过滤全流程测试"""

    def _build_passing_inputs(self, code: str = CODE):
        """构造 apply() 的全部输入，使该 code 通过所有条件。"""
        min1 = make_min1_bars(
            code, QUERY_DATE,
            today_morning_vol=500,       # < 1000×1.1=1100 → A1 通过
            today_afternoon_vol=300,     # < 600×0.8=480 → A2 通过
            hist_morning_vol=1000,
            hist_afternoon_vol=600,
            close_1444=101.0,            # > 100×0.995=99.5 → A3 通过
            open_price=99.5,
        )
        # B 组满足的5分钟K线
        closes = [100.0] * 45
        closes[37] = 101.0   # 14:05 阳线（MA5=100.2，101.0>100.2）
        closes[42] = 100.3
        closes[43] = 100.5
        closes[44] = 101.0
        opens = list(closes)
        opens[37] = 99.0     # 14:05 阳线
        min5 = make_min5_bars(code, QUERY_DATE, closes=closes, opens=opens, day_low=98.0)
        prev_close = pd.Series({code: 99.0})
        return min1, min5, prev_close

    def test_all_conditions_pass_single_code(self):
        """全部条件满足（单股票）→ 返回 [code]"""
        min1, min5, prev_close = self._build_passing_inputs()
        result = IntradayFilter().apply([CODE], QUERY_DATE, min1, min5, prev_close)
        assert result == [CODE]

    def test_a_fail_returns_empty(self):
        """A 组失败（上午放量）→ 返回 []"""
        min1 = make_min1_bars(
            CODE, QUERY_DATE,
            today_morning_vol=1200,  # >= 1000×1.1 → A1 失败
        )
        closes = [100.0] * 45
        min5 = make_min5_bars(CODE, QUERY_DATE, closes=closes)
        prev_close = pd.Series({CODE: 99.0})
        result = IntradayFilter().apply([CODE], QUERY_DATE, min1, min5, prev_close)
        assert result == []

    def test_multi_code_preserves_order(self):
        """多股票：部分通过，顺序与输入 codes 一致"""
        code_a = "000001.XSHE"
        code_b = "000002.XSHE"  # 将会失败（A1 放量）
        code_c = "000003.XSHE"

        min1_a, min5_a, _ = self._build_passing_inputs(code_a)
        min1_c, min5_c, _ = self._build_passing_inputs(code_c)

        # code_b: A1 放量 → 失败
        min1_b = make_min1_bars(code_b, QUERY_DATE, today_morning_vol=1200)
        closes_b = [100.0] * 45
        min5_b = make_min5_bars(code_b, QUERY_DATE, closes=closes_b)

        min1 = pd.concat([min1_a, min1_b, min1_c])
        min5 = pd.concat([min5_a, min5_b, min5_c])
        prev_close = pd.Series({code_a: 99.0, code_b: 99.0, code_c: 99.0})

        result = IntradayFilter().apply([code_a, code_b, code_c], QUERY_DATE, min1, min5, prev_close)
        assert result == [code_a, code_c]

    def test_zero_hist_does_not_filter_on_volume(self):
        """历史数据0天 → 量能条件视为满足，不因此被过滤"""
        min1 = make_min1_bars(
            CODE, QUERY_DATE,
            n_hist_days=0,
            today_morning_vol=9999,   # 若有均量必失败
            today_afternoon_vol=9999,
            close_1444=101.0,         # A3 通过
            open_price=99.5,
        )
        closes = [100.0] * 45
        closes[37] = 101.0
        opens = list(closes)
        opens[37] = 99.0
        min5 = make_min5_bars(CODE, QUERY_DATE, closes=closes, opens=opens, day_low=98.0)
        prev_close = pd.Series({CODE: 99.0})
        result = IntradayFilter().apply([CODE], QUERY_DATE, min1, min5, prev_close)
        assert result == [CODE]
```

- [ ] **Step 2: 运行全流程测试**

```bash
pytest tests/signals/test_intraday_filter.py::TestApply -v
```

预期：4 tests PASSED

- [ ] **Step 3: 运行全套信号测试**

```bash
pytest tests/signals/ -v
```

- [ ] **Step 4: commit**

```bash
git add tests/signals/test_intraday_filter.py
git commit -m "test: add apply() end-to-end tests for IntradayFilter"
```

---

## Task 5：集成测试 + 最终验收

**Files:**
- Test: `tests/signals/test_intraday_filter.py`（集成测试）

- [ ] **Step 1: 追加集成测试（标记 `@pytest.mark.integration`）**

```python
@pytest.mark.integration
class TestIntradayFilterIntegration:
    """
    集成测试：使用聚宽 API 拉取真实分钟数据，端到端验证。
    运行：pytest -m integration tests/signals/test_intraday_filter.py
    """

    def test_real_data_does_not_crash(self):
        """真实分钟数据：apply() 不崩溃，返回值格式正确。"""
        import jqdatasdk as jq
        from data.config_loader import load_config

        cfg = load_config()
        jq.auth(cfg["jqdata"]["username"], cfg["jqdata"]["password"])

        test_date = date(2025, 3, 14)
        test_codes = ["000001.XSHE", "600519.XSHG"]

        # 拉取当日+前5日共6个交易日的1分钟数据
        trading_days = jq.get_trade_days(
            start_date=test_date - pd.Timedelta(days=10),
            end_date=test_date,
        )[-6:]

        dfs1 = []
        for code in test_codes:
            for d in trading_days:
                df = jq.get_price(
                    code,
                    start_date=str(d) + " 09:30:00",
                    end_date=str(d) + " 14:45:00",
                    frequency="1m",
                    fields=["open", "high", "low", "close", "volume", "money"],
                )
                df["code"] = code
                dfs1.append(df)
        min1_bars = pd.concat(dfs1)

        dfs5 = []
        for code in test_codes:
            df5 = jq.get_price(
                code,
                start_date=str(test_date) + " 09:30:00",
                end_date=str(test_date) + " 14:45:00",
                frequency="5m",
                fields=["open", "high", "low", "close", "volume", "money"],
            )
            df5["code"] = code
            dfs5.append(df5)
        min5_bars = pd.concat(dfs5)

        prev_close = pd.Series({"000001.XSHE": 11.5, "600519.XSHG": 1500.0})

        f = IntradayFilter()
        result = f.apply(test_codes, test_date, min1_bars, min5_bars, prev_close)

        assert isinstance(result, list)
        for code in result:
            assert isinstance(code, str)
            assert code in test_codes
```

- [ ] **Step 2: 运行单元测试（排除集成测试）**

```bash
pytest tests/signals/test_intraday_filter.py -v -m "not integration"
```

预期：全部 PASSED（≥ 17 个测试：6+6+7+4）

- [ ] **Step 3: 运行全局测试 + 覆盖率**

```bash
pytest tests/ -v --cov=signals --cov-report=term-missing -m "not integration"
```

预期：
- 全局测试数 ≥ 129（原 112 + 新增 ≥ 17）
- `signals/intraday_filter.py` 覆盖率 ≥ 90%
- 全部 PASSED，0 failures

- [ ] **Step 4: 更新 project memory（里程碑节点）**

在 `~/.claude/projects/.../memory/project_quant_ashares.md` 更新：
- M3b 状态：✅ 已完成，记录测试数和覆盖率
- 当前阶段更新为 "M3b 完成，M5 回测引擎待设计"

- [ ] **Step 5: 最终 commit**

```bash
git add signals/intraday_filter.py tests/signals/test_intraday_filter.py tests/signals/conftest.py
git commit -m "feat: complete M3b IntradayFilter with A/B group conditions and full test coverage"
```

---

## 快速参考

### 关键时间窗口

| 窗口 | 描述 | bar 数量 |
|------|------|---------|
| `[09:30, 14:00)` 1min | A1 上午量 | 180 |
| `[14:00, 14:30)` 1min | A2 午后缩量 | 30 |
| `>= 14:00` 5min | B2 午后阳线检查 | 9（14:00~14:40）|
| 最近3根 5min | B3 连跌检查 | 3 |

### 边界处理

| 场景 | 行为 |
|------|------|
| 历史数据0天 | A1/A2 视为满足 |
| B2 可用bar < 5 | 取实际根数均值（`get_indexer` 安全定位）|
| B3 可用bar < 3 | 视为满足 |
| B4 支撑位 | 高于任意一个即满足 |
| 14:44/09:30 bar 缺失 | skip 该 code |
| volume == 0 | skip 该 code |

### B2 测试数据要点

确保阳线 bar 的 `close` **严格大于** MA5：
- 周边 bars 全为 100.0，阳线 bar 设为 101.0
- MA5 = mean([100.0, 100.0, 100.0, 100.0, 101.0]) = 100.2
- 101.0 > 100.2 ✓
