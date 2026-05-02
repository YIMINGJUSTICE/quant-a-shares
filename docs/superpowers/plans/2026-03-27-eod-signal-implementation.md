# 尾盘选股策略（EODSignal）实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 用 BaoStock 免费数据源替换 JoinQuant，实现基于11个条件的尾盘选股信号（EODSignal），并支持次日开盘出场 + 机会成本追踪。

**Architecture:** 新建 `BaoFetcher`（数据拉取+缓存）和 `EODSignal`（信号计算），修改 `TradeRecord`（新增4个机会成本字段）和 `BacktestEngine`（新增 `simple_exit_mode`），最后更新 `smoke_test.py` 做端到端验证。全程 TDD，每个模块先写测试再写实现。

**Tech Stack:** baostock, pandas, pytest, Python 3.9+

---

## 文件结构

| 文件 | 操作 | 职责 |
|------|------|------|
| `data/bao_fetcher.py` | 新建 | BaoStock 数据拉取、类型转换、缓存 |
| `tests/data/test_bao_fetcher.py` | 新建 | BaoFetcher 单元测试 |
| `backtest/__init__.py` | 修改 | TradeRecord 新增4个字段 |
| `backtest/engine.py` | 修改 | 新增 simple_exit_mode + daily_bar backfill |
| `tests/backtest/test_engine_simple_exit.py` | 新建 | simple_exit_mode 单元测试 |
| `signals/eod_signal.py` | 新建 | EODSignal 11条件入场逻辑 |
| `tests/signals/test_eod_signal.py` | 新建 | EODSignal 单元测试 |
| `run/smoke_test.py` | 修改 | 切换 BaoStock + EODSignal，增加分析输出 |

---

## 背景知识：BaoStock API

BaoStock 是免费 Python 库，安装：`pip install baostock`

关键 API：
```python
import baostock as bs

# 登录（每次运行需要调用一次）
bs.login()

# 获取日线数据
rs = bs.query_history_k_data_plus(
    code="sh.600000",  # sh.XXXXXX 或 sz.XXXXXX
    fields="date,code,open,high,low,close,preclose,volume,amount,turn,pctChg,tradestatus,isST",
    start_date="2022-01-01",
    end_date="2022-12-31",
    frequency="d",
    adjustflag="3",  # 3=不复权
)
data = rs.get_data()  # 返回 DataFrame，所有字段均为字符串

# 获取全部A股列表
rs = bs.query_stock_basic(type_="1", industry="")  # type_="1" 表示股票
data = rs.get_data()  # 含 code, tradeStatus, isST 等列

# 退出
bs.logout()
```

重要：BaoStock 返回的所有字段都是**字符串**，需手动转换为数值类型。缺失值可能为空字符串 `""`。

---

## Task 1：BaoFetcher — 数据拉取与缓存

**Files:**
- Create: `data/bao_fetcher.py`
- Create: `tests/data/test_bao_fetcher.py`

---

- [ ] **Step 1: 安装 baostock**

```bash
cd /Users/zhouyiming/PycharmProjects/quant-a-shares
source venv/bin/activate
pip install baostock
```

Expected: `Successfully installed baostock-X.X.X`

---

- [ ] **Step 2: 写测试文件骨架**

`tests/data/test_bao_fetcher.py`:

```python
# tests/data/test_bao_fetcher.py
"""BaoFetcher 单元测试。

注意：真实 BaoStock 网络调用用 pytest.mark.network 标记，默认跳过。
大部分测试使用纯 pandas/逻辑测试，不需要网络。
"""
import pytest
import pandas as pd
from datetime import date
from pathlib import Path

from data.bao_fetcher import BaoFetcher, _parse_daily_bars


@pytest.fixture
def tmp_fetcher(tmp_path):
    """使用临时目录作为缓存路径的 BaoFetcher。"""
    return BaoFetcher(cache_dir=str(tmp_path / "cache"))


@pytest.fixture
def raw_baostock_rows():
    """模拟 BaoStock query_history_k_data_plus 返回的原始字符串数据。"""
    return [
        {
            "date": "2022-01-04",
            "code": "sh.600000",
            "open": "7.23",
            "high": "7.35",
            "low": "7.18",
            "close": "7.30",
            "preclose": "7.20",
            "volume": "85000000",
            "amount": "620000000",
            "turn": "1.23",
            "pctChg": "1.39",
            "tradestatus": "1",
            "isST": "0",
        },
        {
            "date": "2022-01-04",
            "code": "sz.000001",
            "open": "15.10",
            "high": "15.50",
            "low": "15.00",
            "close": "15.40",
            "preclose": "15.10",
            "volume": "120000000",
            "amount": "1800000000",
            "turn": "3.50",
            "pctChg": "1.99",
            "tradestatus": "1",
            "isST": "0",
        },
    ]
```

Run: `pytest tests/data/test_bao_fetcher.py -v`
Expected: `collected 0 items` (还没写测试函数，文件语法正确即可)

---

- [ ] **Step 3: 写 _parse_daily_bars 的测试**

追加到 `tests/data/test_bao_fetcher.py`:

```python
def test_parse_daily_bars_types(raw_baostock_rows):
    """_parse_daily_bars 应正确转换所有字段类型。"""
    df = _parse_daily_bars(raw_baostock_rows)
    assert df.dtypes["open"] == float
    assert df.dtypes["pctChg"] == float
    assert df.dtypes["turn"] == float
    assert df.dtypes["volume"] == float
    assert df.dtypes["amount"] == float
    assert df.dtypes["tradestatus"] == object  # 保持字符串
    assert df.dtypes["isST"] == object         # 保持字符串
    assert len(df) == 2


def test_parse_daily_bars_missing_turn(raw_baostock_rows):
    """turn 为空字符串时应填充为 0.0，不报错。"""
    raw_baostock_rows[0]["turn"] = ""
    df = _parse_daily_bars(raw_baostock_rows)
    assert df.iloc[0]["turn"] == 0.0


def test_parse_daily_bars_code_format(raw_baostock_rows):
    """code 列保持 sh./sz. 格式。"""
    df = _parse_daily_bars(raw_baostock_rows)
    assert "sh.600000" in df["code"].values
    assert "sz.000001" in df["code"].values
```

Run: `pytest tests/data/test_bao_fetcher.py -v`
Expected: FAIL — `ImportError: cannot import name '_parse_daily_bars' from 'data.bao_fetcher'`

---

- [ ] **Step 4: 实现 _parse_daily_bars**

`data/bao_fetcher.py`:

```python
# data/bao_fetcher.py
"""BaoStock 数据拉取器。

BaoStock 所有字段返回字符串，_parse_daily_bars 负责类型转换。
代码格式：sh.600000（沪市）/ sz.000001（深市），北交所(bj.)在获取股票列表时过滤。
"""
from __future__ import annotations

import hashlib
import json
import os
from datetime import date, datetime
from pathlib import Path
from typing import List, Optional

import pandas as pd

# 数值型字段
_FLOAT_COLS = ["open", "high", "low", "close", "preclose",
               "volume", "amount", "turn", "pctChg"]


def _parse_daily_bars(rows: List[dict]) -> pd.DataFrame:
    """
    将 BaoStock 原始字符串行列表转换为类型正确的 DataFrame。

    - 数值列：空字符串 → 0.0
    - tradestatus / isST：保持字符串
    - date 列：保持字符串（调用方按需转换）
    """
    if not rows:
        cols = ["date", "code"] + _FLOAT_COLS + ["tradestatus", "isST"]
        return pd.DataFrame(columns=cols)

    df = pd.DataFrame(rows)
    for col in _FLOAT_COLS:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col].replace("", "0"), errors="coerce").fillna(0.0)
    return df
```

Run: `pytest tests/data/test_bao_fetcher.py -v`
Expected: 3 tests PASS

---

- [ ] **Step 5: 写 get_all_a_shares 的测试（无网络）**

追加到 `tests/data/test_bao_fetcher.py`:

```python
def test_get_all_a_shares_filters_bj(tmp_fetcher, monkeypatch):
    """get_all_a_shares 应过滤北交所(bj.)代码，只返回 sh./sz.。"""
    import baostock as bs

    # 构造模拟返回
    mock_rows = [
        {"code": "sh.600000", "tradeStatus": "1", "type": "1"},
        {"code": "sz.000001", "tradeStatus": "1", "type": "1"},
        {"code": "bj.430047", "tradeStatus": "1", "type": "1"},  # 北交所，应被过滤
    ]

    class MockResult:
        def get_data(self):
            return pd.DataFrame(mock_rows)

    monkeypatch.setattr(bs, "query_stock_basic", lambda **kwargs: MockResult())
    monkeypatch.setattr(bs, "login", lambda: None)
    monkeypatch.setattr(bs, "logout", lambda: None)

    codes = tmp_fetcher.get_all_a_shares("2022-01-04")
    assert "sh.600000" in codes
    assert "sz.000001" in codes
    assert "bj.430047" not in codes
    assert all(c.startswith("sh.") or c.startswith("sz.") for c in codes)
```

Run: `pytest tests/data/test_bao_fetcher.py::test_get_all_a_shares_filters_bj -v`
Expected: FAIL — `AttributeError: type object 'BaoFetcher' has no attribute 'get_all_a_shares'`

---

- [ ] **Step 6: 实现 BaoFetcher 类（骨架 + get_all_a_shares）**

追加到 `data/bao_fetcher.py`:

```python

class BaoFetcher:
    """
    BaoStock 数据拉取器，带磁盘缓存。

    使用方式：
        fetcher = BaoFetcher(cache_dir="data/cache")
        bars = fetcher.get_daily_bars(["sh.600000", "sz.000001"], "2022-01-01", "2022-12-31")
        codes = fetcher.get_all_a_shares("2022-01-04")
        calendar = fetcher.get_trading_calendar("2022-01-01", "2022-12-31")
    """

    def __init__(self, cache_dir: str = "data/cache") -> None:
        self._cache_dir = Path(cache_dir)
        self._cache_dir.mkdir(parents=True, exist_ok=True)

    def get_all_a_shares(self, date_str: str) -> List[str]:
        """
        返回该日期全部A股代码（仅沪深，过滤北交所 bj. 前缀）。
        使用简单日期缓存，同一天重复调用只拉一次网络。
        """
        cache_path = self._cache_dir / f"universe_{date_str}.json"
        if cache_path.exists():
            return json.loads(cache_path.read_text())

        import baostock as bs
        bs.login()
        try:
            rs = bs.query_stock_basic(type_="1", industry="")
            df = rs.get_data()
        finally:
            bs.logout()

        codes = [
            row for row in df["code"].tolist()
            if isinstance(row, str) and (row.startswith("sh.") or row.startswith("sz."))
        ]
        cache_path.write_text(json.dumps(codes))
        return codes

    def get_trading_calendar(self, start: str, end: str) -> List[date]:
        """
        返回 [start, end] 范围内的交易日列表。
        通过拉取沪市指数（sh.000001）的日线数据推断交易日。
        """
        cache_path = self._cache_dir / f"calendar_{start}_{end}.json"
        if cache_path.exists():
            return [date.fromisoformat(d) for d in json.loads(cache_path.read_text())]

        import baostock as bs
        bs.login()
        try:
            rs = bs.query_history_k_data_plus(
                "sh.000001",
                "date",
                start_date=start,
                end_date=end,
                frequency="d",
            )
            df = rs.get_data()
        finally:
            bs.logout()

        trading_days = sorted(df["date"].tolist())
        cache_path.write_text(json.dumps(trading_days))
        return [date.fromisoformat(d) for d in trading_days]

    def get_daily_bars(
        self,
        codes: List[str],
        start: str,
        end: str,
    ) -> pd.DataFrame:
        """
        批量拉取日线数据，结果缓存为 Parquet。

        Args:
            codes:  股票代码列表，如 ["sh.600000", "sz.000001"]
            start:  开始日期 "YYYY-MM-DD"（调用方需多给 25 个交易日 buffer）
            end:    结束日期 "YYYY-MM-DD"

        Returns:
            DataFrame，列：date(str), code, open, high, low, close, preclose,
                         pctChg(%), turn(%), volume, amount(元), tradestatus, isST
        """
        codes_hash = hashlib.md5(",".join(sorted(codes)).encode()).hexdigest()[:8]
        cache_path = self._cache_dir / f"bao_{start}_{end}_{codes_hash}.parquet"
        if cache_path.exists():
            return pd.read_parquet(cache_path)

        fields = ("date,code,open,high,low,close,preclose,"
                  "volume,amount,turn,pctChg,tradestatus,isST")
        all_rows: List[dict] = []

        import baostock as bs
        bs.login()
        try:
            for code in codes:
                rs = bs.query_history_k_data_plus(
                    code,
                    fields,
                    start_date=start,
                    end_date=end,
                    frequency="d",
                    adjustflag="3",
                )
                df_code = rs.get_data()
                if df_code is not None and not df_code.empty:
                    all_rows.extend(df_code.to_dict("records"))
        finally:
            bs.logout()

        df = _parse_daily_bars(all_rows)
        df.to_parquet(cache_path, index=False)
        return df
```

Run: `pytest tests/data/test_bao_fetcher.py -v`
Expected: 4 tests PASS (test_get_all_a_shares_filters_bj passes, others still pass)

---

- [ ] **Step 7: 写 get_daily_bars 的测试（无网络）**

追加到 `tests/data/test_bao_fetcher.py`:

```python
def test_get_daily_bars_uses_cache(tmp_fetcher, tmp_path, raw_baostock_rows, monkeypatch):
    """第二次调用应读缓存，不再调用网络。"""
    import baostock as bs

    call_count = {"n": 0}

    class MockResult:
        def get_data(self):
            call_count["n"] += 1
            return pd.DataFrame(raw_baostock_rows)

    monkeypatch.setattr(bs, "query_history_k_data_plus", lambda *a, **kw: MockResult())
    monkeypatch.setattr(bs, "login", lambda: None)
    monkeypatch.setattr(bs, "logout", lambda: None)

    codes = ["sh.600000", "sz.000001"]
    # 第一次拉取
    df1 = tmp_fetcher.get_daily_bars(codes, "2022-01-04", "2022-01-04")
    count_after_first = call_count["n"]
    # 第二次应命中缓存
    df2 = tmp_fetcher.get_daily_bars(codes, "2022-01-04", "2022-01-04")
    assert call_count["n"] == count_after_first  # 没有新的网络调用
    assert len(df1) == len(df2)
    assert list(df1.columns) == list(df2.columns)


def test_get_daily_bars_empty_codes(tmp_fetcher, monkeypatch):
    """空 codes 列表应返回空 DataFrame，不报错。"""
    import baostock as bs
    monkeypatch.setattr(bs, "login", lambda: None)
    monkeypatch.setattr(bs, "logout", lambda: None)
    monkeypatch.setattr(bs, "query_history_k_data_plus",
                        lambda *a, **kw: type("R", (), {"get_data": lambda s: pd.DataFrame()})())

    df = tmp_fetcher.get_daily_bars([], "2022-01-01", "2022-12-31")
    assert isinstance(df, pd.DataFrame)
    assert len(df) == 0
```

Run: `pytest tests/data/test_bao_fetcher.py -v`
Expected: All 6 tests PASS

---

- [ ] **Step 8: Commit**

```bash
cd /Users/zhouyiming/PycharmProjects/quant-a-shares
git add data/bao_fetcher.py tests/data/test_bao_fetcher.py
git commit -m "feat: add BaoFetcher with disk cache and 北交所 filtering"
```

---

## Task 2：TradeRecord 新增机会成本字段

**Files:**
- Modify: `backtest/__init__.py:36-47`

---

- [ ] **Step 1: 写失败测试**

`tests/backtest/` 目录下新建 `test_trade_record_fields.py`:

```python
# tests/backtest/test_trade_record_fields.py
from datetime import date
from backtest import TradeRecord


def test_trade_record_new_fields_have_defaults():
    """新增字段应有默认值 0.0，不影响现有构造代码。"""
    r = TradeRecord(
        code="sh.600000",
        signal_type="EOD",
        buy_date=date(2022, 1, 4),
        buy_price=10.0,
        sell_date=date(2022, 1, 5),
        sell_price=10.3,
        exit_reason="next_open_exit",
        pnl_ratio=0.03,
    )
    assert r.sell_day_open == 0.0
    assert r.sell_day_high == 0.0
    assert r.intraday_upside == 0.0
    assert r.market_cap_b == 0.0


def test_trade_record_new_fields_can_be_set():
    """新增字段可以显式赋值。"""
    r = TradeRecord(
        code="sh.600000",
        signal_type="EOD",
        buy_date=date(2022, 1, 4),
        buy_price=10.0,
        sell_date=date(2022, 1, 5),
        sell_price=10.3,
        exit_reason="next_open_exit",
        pnl_ratio=0.03,
        sell_day_open=10.3,
        sell_day_high=10.8,
        intraday_upside=0.0485,
        market_cap_b=120.5,
    )
    assert r.sell_day_high == 10.8
    assert abs(r.intraday_upside - 0.0485) < 1e-9
    assert r.market_cap_b == 120.5
```

Run: `pytest tests/backtest/test_trade_record_fields.py -v`
Expected: FAIL — `TypeError: TradeRecord.__init__() got an unexpected keyword argument 'sell_day_open'`

---

- [ ] **Step 2: 修改 TradeRecord**

`backtest/__init__.py` 中的 `TradeRecord`，在 `pnl_ratio` 后添加4个字段：

```python
@dataclass
class TradeRecord:
    """每笔已完成交易记录。"""
    code: str
    signal_type: str
    buy_date: date
    buy_price: float           # 含买入成本
    sell_date: date
    sell_price: float          # 含卖出成本（已扣除）
    exit_reason: str           # "trailing"/"stop_loss"/"hard_exit"/"limit_down_exit"/"next_open_exit"
    pnl_ratio: float           # (sell_price - buy_price) / buy_price
    # 机会成本追踪字段（simple_exit_mode 日末回填，其他模式保持 0.0）
    sell_day_open: float = 0.0   # = sell_price（引擎日末显式赋值）
    sell_day_high: float = 0.0   # T+1 当日最高价
    intraday_upside: float = 0.0 # (sell_day_high - sell_price) / sell_price
    market_cap_b: float = 0.0    # 买入时流通市值（亿元）
```

Run: `pytest tests/backtest/test_trade_record_fields.py -v`
Expected: 2 tests PASS

---

- [ ] **Step 3: 确认现有测试不受影响**

```bash
pytest tests/ -v --ignore=tests/data/test_bao_fetcher.py -q
```

Expected: 所有现有测试 PASS（新字段有默认值，不影响现有 close_position 调用）

---

- [ ] **Step 4: Commit**

```bash
git add backtest/__init__.py tests/backtest/test_trade_record_fields.py
git commit -m "feat: add opportunity cost fields to TradeRecord"
```

---

## Task 3：BacktestEngine 的 simple_exit_mode

**Files:**
- Modify: `backtest/engine.py`
- Create: `tests/backtest/test_engine_simple_exit.py`

---

- [ ] **Step 1: 写 simple_exit_mode 的集成测试**

`tests/backtest/test_engine_simple_exit.py`:

```python
# tests/backtest/test_engine_simple_exit.py
"""
测试 BacktestEngine 的 simple_exit_mode。

simple_exit_mode=True 时：
1. 不调用 intraday_filter_fn 和 data_fn（分钟数据）
2. 持仓满1天后以 next_day_open_fn 价格出场，reason="next_open_exit"
3. 出场后回填 sell_day_open / sell_day_high / intraday_upside
"""
import pytest
from datetime import date
from unittest.mock import MagicMock

import pandas as pd

from backtest.engine import BacktestEngine
from signals import SignalResult


@pytest.fixture
def simple_params():
    return {
        "backtest": {
            "buy_cost_rate": 0.0003,
            "sell_cost_rate": 0.0013,
            "initial_cash": 1_000_000,
        },
        "risk": {
            "position_sizing": {"base_pct": 0.10, "max_positions": 10},
            "circuit_breaker": {
                "consecutive_losses": 3,
                "weekly_loss_pct": 0.05,
                "monthly_loss_pct": 0.10,
            },
            "reduced_ratio": 0.5,
        },
    }


@pytest.fixture
def trading_days():
    return [
        date(2022, 1, 4),  # 周二
        date(2022, 1, 5),  # 周三
        date(2022, 1, 6),  # 周四
    ]


def test_simple_exit_mode_exits_next_day(simple_params, trading_days):
    """
    T日信号 → T+1 日开盘出场，exit_reason = "next_open_exit"。
    """
    engine = BacktestEngine(simple_params)

    # T日（2022-01-04）有1个信号
    def signal_fn(d):
        if d == date(2022, 1, 4):
            return [SignalResult(code="sh.600000", signal_type="EOD", score=1.0, query_date=d)]
        return []

    # prev_close（买入价参考）
    def prev_close_fn(code, d):
        return 10.0

    # T+1 开盘价 = 10.5
    def next_day_open_fn(code, d):
        return 10.5

    # T+1 最高价 = 11.0（用于回填 sell_day_high）
    def daily_bar_fn(code, d):
        return pd.Series({"open": 10.5, "high": 11.0, "low": 10.2, "close": 10.8,
                          "is_limit_down": False})

    result = engine.run(
        start_date=date(2022, 1, 4),
        end_date=date(2022, 1, 6),
        trading_days=trading_days,
        signal_fn=signal_fn,
        intraday_filter_fn=None,     # simple_exit_mode 不需要
        market_regime_fn=None,        # simple_exit_mode 不需要
        data_fn=None,                 # simple_exit_mode 不需要
        prev_close_fn=prev_close_fn,
        daily_bar_fn=daily_bar_fn,
        simple_exit_mode=True,
        next_day_open_fn=next_day_open_fn,
    )

    assert len(result.trades) == 1
    trade = result.trades[0]
    assert trade.exit_reason == "next_open_exit"
    assert trade.buy_date == date(2022, 1, 4)
    assert trade.sell_date == date(2022, 1, 5)
    # sell_price = 10.5 * (1 - 0.0013)
    expected_sell = 10.5 * (1 - 0.0013)
    assert abs(trade.sell_price - expected_sell) < 0.01


def test_simple_exit_mode_backfills_opportunity_cost(simple_params, trading_days):
    """
    出场后 sell_day_high 和 intraday_upside 应被正确回填。
    """
    engine = BacktestEngine(simple_params)

    def signal_fn(d):
        if d == date(2022, 1, 4):
            return [SignalResult(code="sh.600000", signal_type="EOD", score=1.0, query_date=d)]
        return []

    def prev_close_fn(code, d): return 10.0
    def next_day_open_fn(code, d): return 10.5  # sell_price_raw

    def daily_bar_fn(code, d):
        return pd.Series({"open": 10.5, "high": 11.2, "low": 10.3, "close": 10.9,
                          "is_limit_down": False})

    result = engine.run(
        start_date=date(2022, 1, 4),
        end_date=date(2022, 1, 6),
        trading_days=trading_days,
        signal_fn=signal_fn,
        intraday_filter_fn=None,
        market_regime_fn=None,
        data_fn=None,
        prev_close_fn=prev_close_fn,
        daily_bar_fn=daily_bar_fn,
        simple_exit_mode=True,
        next_day_open_fn=next_day_open_fn,
    )

    assert len(result.trades) == 1
    trade = result.trades[0]
    assert trade.sell_day_high == 11.2
    assert trade.sell_day_open == trade.sell_price
    # intraday_upside = (sell_day_high - sell_price) / sell_price
    # sell_price = 10.5 * (1 - 0.0013)
    expected_sell = 10.5 * (1 - 0.0013)
    expected_upside = (11.2 - expected_sell) / expected_sell
    assert abs(trade.intraday_upside - expected_upside) < 1e-6
```

Run: `pytest tests/backtest/test_engine_simple_exit.py -v`
Expected: FAIL — `TypeError: run() got an unexpected keyword argument 'simple_exit_mode'`

---

- [ ] **Step 2: 修改 BacktestEngine.run() 签名**

`backtest/engine.py` 中 `run()` 方法，添加3个新参数，将 `intraday_filter_fn`、`market_regime_fn`、`data_fn` 改为 Optional：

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
) -> BacktestResult:
```

导入头部加 `Optional` (已有则跳过)。

---

- [ ] **Step 3: 实现 simple_exit_mode 的主循环路径**

`backtest/engine.py` 中 `run()` 方法，在 `days_in_range` 循环内，在步骤 3 之后，用 `if simple_exit_mode:` 分支替换步骤 4：

**步骤 3 修改**（simple_exit_mode 下不调用 intraday_filter_fn 和 market_regime_fn）：

```python
# ── 步骤3：获取当日信号 ───────────────────────────────────────────
if simple_exit_mode:
    passing_signals = [
        s for s in signal_fn(trading_day)
        if s.code not in portfolio.positions
    ]
else:
    # simple_exit_mode=False 时，三个回调均为必填
    assert market_regime_fn is not None, "market_regime_fn required when simple_exit_mode=False"
    assert intraday_filter_fn is not None, "intraday_filter_fn required when simple_exit_mode=False"
    assert data_fn is not None, "data_fn required when simple_exit_mode=False"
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
```

**步骤 4 修改**（simple_exit_mode 下：hold_days >= 1 → 次日开盘价出场，然后回填机会成本）：

```python
# ── 步骤4：出场逻辑 ────────────────────────────────────────────────
closing_prices: Dict[str, float] = {}
today_closed_trades: List[TradeRecord] = []   # 用于日末回填

if simple_exit_mode:
    for code in list(portfolio.positions.keys()):
        pos = portfolio.positions.get(code)
        if pos is None:
            continue
        if pos.hold_days >= 1:
            open_price = next_day_open_fn(code, trading_day)
            record = portfolio.close_position(
                code, open_price, self._sell_cost, trading_day, "next_open_exit"
            )
            trades.append(record)
            today_closed_trades.append(record)
            risk_state = self._update_risk_state(risk_state, record)
        else:
            # 持仓第0天（买入当日），用当日日线 close 估算净值
            try:
                bar = daily_bar_fn(code, trading_day)
                closing_prices[code] = float(bar["close"])
            except Exception:
                closing_prices[code] = portfolio.positions[code].buy_price

    # 日末回填机会成本字段
    for record in today_closed_trades:
        try:
            bar = daily_bar_fn(record.code, record.sell_date)
            record.sell_day_open = record.sell_price   # cost-adjusted sell price
            record.sell_day_high = float(bar["high"])  # raw market high
            # intraday_upside: 以实际成交价（含手续费）为基准，衡量未抓住的日内空间
            record.intraday_upside = (record.sell_day_high - record.sell_price) / record.sell_price
        except Exception:
            pass  # 数据缺失时保持 0.0

else:
    # ── 原有 ExitTracker 逻辑（保持不变）────────────────────────────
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
                code, exit_event.exit_price, self._sell_cost,
                trading_day, exit_event.exit_reason
            )
            trades.append(record)
            risk_state = self._update_risk_state(risk_state, record)
        else:
            new_status = "limit_down_pending" if is_ld else "active"
            portfolio.update_position_state(code, new_peak, new_trailing, new_status)
            if not min1.empty:
                closing_prices[code] = float(min1.iloc[-1]["close"])
```

**步骤 5 修改**（simple_exit_mode 下跳过 circuit_breaker 和 regime 控制，直接开仓）：

```python
# ── 步骤5：开仓 ──────────────────────────────────────────────────
if passing_signals:
    if simple_exit_mode:
        # 简单仓位：每只固定 10% 总资金，不调用 circuit_breaker
        from risk import SizedOrder
        orders = []
        size_yuan = portfolio.nav(closing_prices) * 0.10
        for sig in passing_signals:
            if sig.code not in portfolio.positions:
                orders.append(SizedOrder(
                    code=sig.code,
                    signal_type=sig.signal_type,
                    size_yuan=size_yuan,
                ))
    else:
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
            pass
```

---

- [ ] **Step 4: 运行测试**

```bash
pytest tests/backtest/test_engine_simple_exit.py -v
```

Expected: 2 tests PASS

---

- [ ] **Step 5: 确认现有测试不受影响**

```bash
pytest tests/ -q
```

Expected: 所有现有测试 PASS（原有 run() 调用路径不受影响）

---

- [ ] **Step 6: Commit**

```bash
git add backtest/engine.py tests/backtest/test_engine_simple_exit.py
git commit -m "feat: add simple_exit_mode to BacktestEngine for next-day open exit"
```

---

## Task 4：EODSignal — 11 条件尾盘选股

**Files:**
- Create: `signals/eod_signal.py`
- Create: `tests/signals/test_eod_signal.py`

---

- [ ] **Step 1: 写测试骨架和辅助数据生成器**

`tests/signals/test_eod_signal.py`:

```python
# tests/signals/test_eod_signal.py
"""
EODSignal 单元测试。

测试策略：构造最小满足/最小违反数据集，逐条验证每个条件。
daily_bars 格式：date(str), code(str), open, high, low, close, preclose,
                 pctChg(%), turn(%), volume, amount(元), tradestatus(str), isST(str)
"""
import pytest
from datetime import date
import pandas as pd
import numpy as np

from signals.eod_signal import EODSignal


def _make_bars(n_days: int = 30, code: str = "sh.600000") -> pd.DataFrame:
    """
    生成 n_days 天的合规日线数据（默认满足所有条件）。

    基准参数：
    - pctChg = 3.5%（满足条件5）
    - turn = 5.0%（满足条件6）
    - volume 均匀分布（量比 = 1.0，不满足条件7；调用方按需修改）
    - 振幅 = 3%（满足条件8）
    - MA5 > MA10 > MA20（价格稳定上升）
    - 第15日 pctChg = 10.0（满足条件11）
    """
    start = pd.Timestamp("2022-01-04")
    dates = pd.bdate_range(start, periods=n_days)
    prices = np.linspace(10.0, 15.0, n_days)  # 稳定上升，MA 多头排列

    rows = []
    for i, (ts, price) in enumerate(zip(dates, prices)):
        pct_chg = 3.5
        if i == 14:  # 第15日涨停（条件11）
            pct_chg = 10.0

        rows.append({
            "date": ts.strftime("%Y-%m-%d"),
            "code": code,
            "open": price * 0.99,
            "high": price * 1.015,
            "low": price * 0.985,
            "close": price,
            "preclose": prices[i - 1] if i > 0 else price * 0.965,
            "volume": 1_000_000.0,
            "amount": price * 1_000_000 * 100,  # market_cap ≈ amount*100/turn/1e8 = price*1e6*100*100/(5*1e8)
            "turn": 5.0,
            "pctChg": pct_chg,
            "tradestatus": "1",
            "isST": "0",
        })
    return pd.DataFrame(rows)


@pytest.fixture
def signal():
    return EODSignal()
```

Run: `pytest tests/signals/test_eod_signal.py -v`
Expected: `collected 0 items`（文件语法正确）

---

- [ ] **Step 2: 写"基准场景通过"测试**

追加到 `tests/signals/test_eod_signal.py`:

```python
def test_base_case_passes(signal):
    """默认合规数据 + 量比 > 1.5 → 信号触发。"""
    bars = _make_bars(30)
    # 最后一天（query_date）将量比改为 2.0
    bars.loc[bars.index[-1], "volume"] = 2_000_000.0  # 前5日均量=1e6，今日=2e6 → 量比=2.0
    # 将 pctChg 最后一天改为 4.0
    bars.loc[bars.index[-1], "pctChg"] = 4.0

    query_date = date(2022, 2, 14)  # 周一（非周五）
    results = signal.compute(query_date, bars)
    assert len(results) == 1
    assert results[0].code == "sh.600000"
    assert results[0].signal_type == "EOD"


def test_friday_excluded(signal):
    """周五不产生信号（条件4）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 2_000_000.0
    query_date = date(2022, 2, 18)  # 周五
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_st_excluded(signal):
    """ST 股票不产生信号（条件3）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 2_000_000.0
    bars.loc[bars.index[-1], "isST"] = "1"
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_paused_excluded(signal):
    """停牌股票不产生信号（条件2）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 2_000_000.0
    bars.loc[bars.index[-1], "tradestatus"] = "0"
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_pctchg_too_low(signal):
    """涨幅 < 2% 不产生信号（条件5下限）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 2_000_000.0
    bars.loc[bars.index[-1], "pctChg"] = 1.5
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_pctchg_too_high(signal):
    """涨幅 > 7% 不产生信号（条件5上限）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 2_000_000.0
    bars.loc[bars.index[-1], "pctChg"] = 7.5
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_turn_too_low(signal):
    """换手率 < 3% 不产生信号（条件6下限）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 2_000_000.0
    bars["turn"] = 2.0  # 全部改低
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_turn_too_high(signal):
    """换手率 > 12% 不产生信号（条件6上限）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 2_000_000.0
    bars["turn"] = 13.0  # 超过12%上限
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_ma_not_aligned(signal):
    """MA 非多头排列时不产生信号（条件10）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 2_000_000.0
    # 将最后10天价格改为下降，使 MA5 < MA10（均线空头排列）
    prices = list(bars["close"])
    for i in range(-10, 0):
        prices[i] = prices[i] * (1 - 0.02 * abs(i))  # 递减
    bars["close"] = prices
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_volume_ratio_too_low(signal):
    """量比 <= 1.5 不产生信号（条件7）。"""
    bars = _make_bars(30)
    # 所有行 volume 相同 → 量比 = 1.0
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


# 注意：条件9（当日未涨停，pctChg < 9.5）在当前参数下是条件5（pctChg ≤ 7.0）的子集，
# 无法用合法数据单独触发条件9而绕过条件5。此条件保留是为了语义清晰，无法被单独测试。


def test_amplitude_too_high(signal):
    """振幅 >= 7% 不产生信号（条件8）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 2_000_000.0
    # 振幅 = (high - low) / preclose > 0.07
    bars.loc[bars.index[-1], "high"] = bars.iloc[-1]["preclose"] * 1.08
    bars.loc[bars.index[-1], "low"] = bars.iloc[-1]["preclose"] * 0.99
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_no_recent_limit_up(signal):
    """近20日无涨停记录 → 不产生信号（条件11）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 2_000_000.0
    # 将第15日的涨停改回正常涨幅
    bars.loc[bars.index[14], "pctChg"] = 3.0
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_market_cap_too_small(signal):
    """市值 < 50亿 不产生信号（条件1）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 2_000_000.0
    # market_cap_b = amount * 100 / turn / 1e8
    # 要让 market_cap_b < 50，令 amount = 50 * 1e8 * turn / 100 * 0.5 = 非常小
    bars.loc[bars.index[-1], "amount"] = 1_000_000.0  # 1e6 元 → cap ≈ 0.02亿
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_market_cap_b_recorded(signal):
    """market_cap_b 应正确计算并记录在 SignalResult.market_cap_b 中。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 2_000_000.0
    bars.loc[bars.index[-1], "amount"] = 500_000_000.0  # 5e8 元
    bars.loc[bars.index[-1], "turn"] = 5.0              # 5%
    # market_cap_b = 5e8 * 100 / 5 / 1e8 = 100亿

    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 1
    assert abs(results[0].market_cap_b - 100.0) < 0.1
```

Run: `pytest tests/signals/test_eod_signal.py -v`
Expected: FAIL — `ImportError: cannot import name 'EODSignal'`

---

- [ ] **Step 3: 实现 EODSignal**

`signals/eod_signal.py`:

```python
# signals/eod_signal.py
"""
EODSignal：尾盘选股策略信号。

T 日收盘后调用 compute()，返回满足全部条件的股票列表。
条件执行顺序（尽早排除 + 防除零）：
  2→3→4→6→5→8→9→7→10→11→1（市值）
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import List

import pandas as pd

from signals import SignalResult


@dataclass
class EODSignalResult(SignalResult):
    """EODSignal 的输出，扩展 SignalResult，增加市值记录。"""
    market_cap_b: float = 0.0   # 流通市值（亿元），用于回测后分析


class EODSignal:
    """
    尾盘选股信号（无状态，可重复调用）。

    使用方式：
        signal = EODSignal()
        results = signal.compute(query_date, daily_bars)

    daily_bars 格式：
        DataFrame，列：date(str), code, open, high, low, close, preclose,
                       pctChg(%), turn(%), volume, amount(元), tradestatus(str), isST(str)
        必须包含 query_date 当日及之前至少 25 个交易日的数据（MA20 + buffer）。
    """

    # 参数常量
    MARKET_CAP_MIN_B = 50.0    # 流通市值下限（亿元）
    MARKET_CAP_MAX_B = 500.0   # 流通市值上限（亿元）
    PCTCHG_MIN = 2.0           # 涨幅下限（%）
    PCTCHG_MAX = 7.0           # 涨幅上限（%）
    TURN_MIN = 3.0             # 换手率下限（%）
    TURN_MAX = 12.0            # 换手率上限（%）
    VOLUME_RATIO_MIN = 1.5     # 量比下限
    AMPLITUDE_MAX = 0.07       # 振幅上限（小数）
    LIMIT_UP_THRESHOLD = 9.5   # 主板涨停阈值（%）
    RECENT_WINDOW = 20         # 近N日涨停回溯窗口

    def compute(
        self,
        query_date: date,
        daily_bars: pd.DataFrame,
    ) -> List[EODSignalResult]:
        """
        计算 query_date 当日满足全部条件的股票。

        Args:
            query_date:  信号日期（当日收盘后调用）
            daily_bars:  含 query_date 当日及之前至少25个交易日的日线数据

        Returns:
            通过全部条件的 EODSignalResult 列表，按 market_cap_b 降序排列
        """
        query_str = query_date.strftime("%Y-%m-%d")

        # 条件4：非周五（提前排除，无需数据）
        if query_date.weekday() == 4:
            return []

        # 取当日截面数据
        today = daily_bars[daily_bars["date"] == query_str].copy()
        if today.empty:
            return []

        # 条件2：非停牌
        today = today[today["tradestatus"] == "1"]
        if today.empty:
            return []

        # 条件3：非ST
        today = today[today["isST"] == "0"]
        if today.empty:
            return []

        # 条件6：换手率（先过滤，保证后续市值计算 turn > 0）
        today = today[(today["turn"] >= self.TURN_MIN) & (today["turn"] <= self.TURN_MAX)]
        if today.empty:
            return []

        # 条件5：涨幅
        today = today[(today["pctChg"] >= self.PCTCHG_MIN) & (today["pctChg"] <= self.PCTCHG_MAX)]
        if today.empty:
            return []

        # 条件8：振幅（小数单位）
        today = today[(today["high"] - today["low"]) / today["preclose"].clip(lower=0.01) < self.AMPLITUDE_MAX]
        if today.empty:
            return []

        # 条件9：当日未涨停
        today = today[today["pctChg"] < self.LIMIT_UP_THRESHOLD]
        if today.empty:
            return []

        # 条件7：量比（需历史窗口）
        today = self._filter_volume_ratio(today, daily_bars, query_str)
        if today.empty:
            return []

        # 条件10：MA 多头排列
        today = self._filter_ma_alignment(today, daily_bars, query_str)
        if today.empty:
            return []

        # 条件11：近20日有涨停
        today = self._filter_recent_limit_up(today, daily_bars, query_str)
        if today.empty:
            return []

        # 条件1：市值过滤（turn > 0 已由条件6保证）
        today["market_cap_b"] = today["amount"] * 100 / today["turn"] / 1e8
        today = today[
            (today["market_cap_b"] >= self.MARKET_CAP_MIN_B) &
            (today["market_cap_b"] <= self.MARKET_CAP_MAX_B)
        ]

        results = [
            EODSignalResult(
                code=row["code"],
                signal_type="EOD",
                score=1.0,
                query_date=query_date,
                market_cap_b=round(float(row["market_cap_b"]), 2),
            )
            for _, row in today.iterrows()
        ]
        return sorted(results, key=lambda r: r.market_cap_b, reverse=True)

    # ── 私有辅助方法 ──────────────────────────────────────────────────

    def _filter_volume_ratio(
        self,
        today: pd.DataFrame,
        all_bars: pd.DataFrame,
        query_str: str,
    ) -> pd.DataFrame:
        """过滤量比 > 1.5 的股票（volume / 近5日均量）。"""
        # 取 query_str 之前（不含当日）的历史数据
        hist = all_bars[all_bars["date"] < query_str].copy()
        # 按 code 计算近5日均量
        vol5 = (
            hist.sort_values("date")
            .groupby("code")["volume"]
            .apply(lambda s: s.tail(5).mean())
        )
        valid_codes = []
        for _, row in today.iterrows():
            code = row["code"]
            avg_vol = vol5.get(code, 0)
            if avg_vol > 0 and row["volume"] / avg_vol > self.VOLUME_RATIO_MIN:
                valid_codes.append(code)
        return today[today["code"].isin(valid_codes)]

    def _filter_ma_alignment(
        self,
        today: pd.DataFrame,
        all_bars: pd.DataFrame,
        query_str: str,
    ) -> pd.DataFrame:
        """过滤 MA5 > MA10 > MA20 的股票。"""
        hist_with_today = all_bars[all_bars["date"] <= query_str].copy()
        valid_codes = []
        for _, row in today.iterrows():
            code = row["code"]
            code_bars = (
                hist_with_today[hist_with_today["code"] == code]
                .sort_values("date")["close"]
                .tail(25)
            )
            if len(code_bars) < 20:
                continue
            ma5 = code_bars.tail(5).mean()
            ma10 = code_bars.tail(10).mean()
            ma20 = code_bars.tail(20).mean()
            if ma5 > ma10 > ma20:
                valid_codes.append(code)
        return today[today["code"].isin(valid_codes)]

    def _filter_recent_limit_up(
        self,
        today: pd.DataFrame,
        all_bars: pd.DataFrame,
        query_str: str,
    ) -> pd.DataFrame:
        """过滤近20日有涨停记录的股票（不含当日）。"""
        hist = all_bars[all_bars["date"] < query_str].copy()
        valid_codes = []
        for _, row in today.iterrows():
            code = row["code"]
            recent = (
                hist[hist["code"] == code]
                .sort_values("date")
                .tail(self.RECENT_WINDOW)
            )
            if recent.empty:
                continue
            if (recent["pctChg"] >= self.LIMIT_UP_THRESHOLD).any():
                valid_codes.append(code)
        return today[today["code"].isin(valid_codes)]
```

注意：`EODSignalResult` 扩展了 `SignalResult`，需要在 `signals/__init__.py` 中确认 `SignalResult` 是 dataclass 且可以被继承（它是 `@dataclass`，可直接继承）。

Run: `pytest tests/signals/test_eod_signal.py -v`
Expected: 12 tests PASS（或接近 — 可能有1-2个因测试数据边界需微调）

---

- [ ] **Step 4: 运行全量测试**

```bash
pytest tests/ -q
```

Expected: 所有测试 PASS

---

- [ ] **Step 5: Commit**

```bash
git add signals/eod_signal.py tests/signals/test_eod_signal.py
git commit -m "feat: implement EODSignal with 11-condition AND logic"
```

---

## Task 5：smoke_test.py — BaoStock 端到端集成

**Files:**
- Modify: `run/smoke_test.py`（大幅重写）

---

- [ ] **Step 1: 先阅读当前 smoke_test.py**

```bash
cat run/smoke_test.py | head -80
```

---

- [ ] **Step 2: 重写 smoke_test.py**

`run/smoke_test.py`（完整替换）:

```python
# run/smoke_test.py
"""
尾盘选股策略冒烟测试（BaoStock 版本）。

用法：
    python run/smoke_test.py                    # 全量回测 2022-2024
    python run/smoke_test.py --start 2023-01-01 --end 2023-12-31
    python run/smoke_test.py --max-stocks 100   # 快速验证（抽样100只股票）
    python run/smoke_test.py --report output/report.html
"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import date, datetime
from pathlib import Path
from typing import List, Tuple

import pandas as pd

# 项目根路径加入 sys.path
sys.path.insert(0, str(Path(__file__).parent.parent))

from backtest.engine import BacktestEngine
from backtest.report import generate_html_report
from data.bao_fetcher import BaoFetcher
from signals.eod_signal import EODSignal
from signals import SignalResult


def main():
    parser = argparse.ArgumentParser(description="尾盘选股策略冒烟测试")
    parser.add_argument("--start", default="2022-01-01", help="回测开始日期 YYYY-MM-DD")
    parser.add_argument("--end", default="2024-12-31", help="回测结束日期 YYYY-MM-DD")
    parser.add_argument("--max-stocks", type=int, default=None,
                        help="限制股票数量（用于快速验证）")
    parser.add_argument("--report", default=None,
                        help="生成 HTML 报告的输出路径")
    args = parser.parse_args()

    start_date = date.fromisoformat(args.start)
    end_date = date.fromisoformat(args.end)

    print(f"[配置] 回测区间：{start_date} ~ {end_date}")
    print("[初始化] 连接 BaoStock...")

    fetcher = BaoFetcher(cache_dir="data/cache")

    # ── 1. 获取交易日历 ──────────────────────────────────────────────
    print("[数据] 获取交易日历...")
    # buffer：多拉 25 个交易日用于 MA/量比计算
    buffer_start = "2021-11-01"  # 2022-01-01 往前约 40 个交易日
    trading_days = fetcher.get_trading_calendar(buffer_start, args.end)
    backtest_days = [d for d in trading_days if start_date <= d <= end_date]
    print(f"  回测交易日：{len(backtest_days)} 天")

    # ── 2. 获取股票宇宙 ──────────────────────────────────────────────
    print("[数据] 获取A股列表...")
    all_codes = fetcher.get_all_a_shares(args.start)
    if args.max_stocks:
        all_codes = all_codes[: args.max_stocks]
        print(f"  使用 {len(all_codes)} 只股票（--max-stocks 模式）")
    else:
        print(f"  全市场：{len(all_codes)} 只股票")

    # ── 3. 拉取日线数据（含 buffer）──────────────────────────────────
    print("[数据] 拉取日线数据（含 25 日 buffer）...")
    t0 = time.time()
    daily_bars = fetcher.get_daily_bars(all_codes, buffer_start, args.end)
    print(f"  完成，耗时 {time.time() - t0:.1f}s，共 {len(daily_bars):,} 行")

    # ── 4. 构造回调函数 ──────────────────────────────────────────────
    eod_signal = EODSignal()

    def signal_fn(d: date) -> List[SignalResult]:
        return eod_signal.compute(d, daily_bars)

    def prev_close_fn(code: str, d: date) -> float:
        """取该股票最近一个有效收盘价作为买入价参考。"""
        date_str = d.strftime("%Y-%m-%d")
        rows = daily_bars[
            (daily_bars["code"] == code) & (daily_bars["date"] < date_str)
        ].sort_values("date")
        if rows.empty:
            return 0.0
        return float(rows.iloc[-1]["close"])

    def next_day_open_fn(code: str, d: date) -> float:
        """取该股票当日开盘价。"""
        date_str = d.strftime("%Y-%m-%d")
        rows = daily_bars[
            (daily_bars["code"] == code) & (daily_bars["date"] == date_str)
        ]
        if rows.empty:
            return prev_close_fn(code, d)  # 无数据时用前收
        return float(rows.iloc[0]["open"])

    def daily_bar_fn(code: str, d: date) -> pd.Series:
        """取该股票当日日线 bar。"""
        date_str = d.strftime("%Y-%m-%d")
        rows = daily_bars[
            (daily_bars["code"] == code) & (daily_bars["date"] == date_str)
        ]
        if rows.empty:
            return pd.Series({"open": 0.0, "high": 0.0, "low": 0.0, "close": 0.0,
                               "is_limit_down": False})
        r = rows.iloc[0]
        return pd.Series({
            "open": float(r["open"]),
            "high": float(r["high"]),
            "low": float(r["low"]),
            "close": float(r["close"]),
            "is_limit_down": False,
        })

    # ── 5. 运行回测 ──────────────────────────────────────────────────
    params = {
        "backtest": {
            "buy_cost_rate": 0.0003,
            "sell_cost_rate": 0.0013,
            "initial_cash": 1_000_000,
        },
        "risk": {
            "position_sizing": {"base_pct": 0.10, "max_positions": 10},
            "circuit_breaker": {
                "consecutive_losses": 3,
                "weekly_loss_pct": 0.05,
                "monthly_loss_pct": 0.10,
            },
            "reduced_ratio": 0.5,
        },
    }

    print("\n[回测] 开始运行...")
    t1 = time.time()
    engine = BacktestEngine(params)
    result = engine.run(
        start_date=start_date,
        end_date=end_date,
        trading_days=trading_days,
        signal_fn=signal_fn,
        intraday_filter_fn=None,
        market_regime_fn=None,
        data_fn=None,
        prev_close_fn=prev_close_fn,
        daily_bar_fn=daily_bar_fn,
        simple_exit_mode=True,
        next_day_open_fn=next_day_open_fn,
    )
    print(f"[回测] 完成，耗时 {time.time() - t1:.1f}s")

    # ── 6. 打印核心指标 ──────────────────────────────────────────────
    m = result.metrics
    print("\n" + "=" * 50)
    print("  核心指标")
    print("=" * 50)
    print(f"  总交易笔数：{len(result.trades)}")
    print(f"  胜率：{m.get('win_rate', 0):.1%}")
    print(f"  年化收益：{m.get('annual_return', 0):.1%}")
    print(f"  最大回撤：{m.get('max_drawdown', 0):.1%}")
    print(f"  夏普比率：{m.get('sharpe_ratio', 0):.2f}")

    # ── 7. 机会成本分析 ──────────────────────────────────────────────
    if result.trades:
        upsides = [t.intraday_upside for t in result.trades]
        market_caps = [t.market_cap_b for t in result.trades if t.market_cap_b > 0]

        print("\n  机会成本分析（卖出当日日内最高 vs 开盘价）")
        print(f"  intraday_upside 中位数：{pd.Series(upsides).median():.2%}")
        print(f"  intraday_upside 均值：{pd.Series(upsides).mean():.2%}")
        print(f"  intraday_upside > 2% 占比：{sum(u > 0.02 for u in upsides) / len(upsides):.1%}")

        if market_caps:
            caps = pd.Series(market_caps)
            print(f"\n  市值分布（亿元）")
            print(f"  中位数：{caps.median():.1f}  均值：{caps.mean():.1f}")
            print(f"  < 100亿：{(caps < 100).sum()} 笔  100-200亿：{((caps >= 100) & (caps < 200)).sum()} 笔  > 200亿：{(caps >= 200).sum()} 笔")

    # ── 8. 生成 HTML 报告 ────────────────────────────────────────────
    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        path = generate_html_report(
            result,
            output_path=args.report,
            title=f"尾盘选股策略回测 {args.start}~{args.end}",
            auto_open=True,
        )
        print(f"\n[报告] 已生成：{path}")


if __name__ == "__main__":
    main()
```

---

- [ ] **Step 3: 快速验证语法（不运行网络）**

```bash
cd /Users/zhouyiming/PycharmProjects/quant-a-shares
source venv/bin/activate
python -c "from run.smoke_test import main; print('语法 OK')" 2>/dev/null || python run/smoke_test.py --help
```

Expected: 显示 help 信息，无导入错误

---

- [ ] **Step 4: 运行小规模冒烟测试（100只股票，1年）**

```bash
cd /Users/zhouyiming/PycharmProjects/quant-a-shares
source venv/bin/activate
python run/smoke_test.py --start 2023-01-01 --end 2023-12-31 --max-stocks 100
```

Expected:
- 完成运行，无崩溃
- 输出核心指标（交易笔数 > 0）
- 机会成本分析有数据

---

- [ ] **Step 5: 运行全量回测（2022-2024，生成报告）**

```bash
python run/smoke_test.py \
    --start 2022-01-01 \
    --end 2024-12-31 \
    --report output/eod_report.html
```

Expected:
- 完成运行（< 10 分钟）
- 生成 `output/eod_report.html`，浏览器自动打开
- 指标：胜率 ≥ 50%，年化 > 0%

---

- [ ] **Step 6: Commit**

```bash
git add run/smoke_test.py
git commit -m "feat: rewrite smoke_test to use BaoFetcher + EODSignal + simple_exit_mode"
```

---

## Task 6：验收

- [ ] **Step 1: 全量测试通过**

```bash
pytest tests/ -v -q
```

Expected: 所有测试 PASS

---

- [ ] **Step 2: 性能验收（先跑小规模计时）**

```bash
time python run/smoke_test.py --start 2022-01-04 --end 2022-01-14 --max-stocks 5000
```

Expected：10 个交易日完成，总耗时 < 50 秒（即 < 5s/天）。如果超时，在进行全量回测之前排查瓶颈。

---

- [ ] **Step 3: 验收指标（全量回测完成后填写）**

运行全量回测后，确认：

| 指标 | 最低标准 | 实际值 |
|------|---------|--------|
| 总交易笔数 | > 0 | _____ |
| 胜率 | ≥ 50% | _____ |
| 年化收益 | > 0% | _____ |
| 全量3年回测耗时 | < 10 分钟 | _____ |
| intraday_upside 中位数 | 有记录 | _____ |
| market_cap_b 分布 | 有记录 | _____ |

---

- [ ] **Step 3: 清理过时任务**（可选）

smoke_test 中已不再使用的 JQ 相关代码（--fast-exit、build_synthetic_data_fn 等）已被新版本替换，无需单独清理。

---

- [ ] **Step 4: 更新 memory（必须）**

将回测结果关键数字写入 `~/.claude/projects/-Users-zhouyiming/memory/project_quant_ashares.md`，包括：
- 策略切换原因
- 新策略关键参数
- 回测结果数字

---
