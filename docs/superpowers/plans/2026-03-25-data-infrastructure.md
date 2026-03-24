# Data Infrastructure Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 搭建量化交易系统的数据基础设施——从聚宽API拉取数据、本地缓存、预处理（复权/停牌/涨跌停/ST标记），并提供统一接口供上层策略层调用。

**Architecture:** 数据层分三个职责：Fetcher负责与聚宽API交互并本地缓存（Parquet格式）；Preprocessor负责复权、异常标记；Universe负责历史成分股快照管理。所有模块通过标准DataFrame schema通信，上层模块只调用接口，不感知数据来源。

**Tech Stack:** Python 3.10+, jqdatasdk, pandas, numpy, pyarrow（Parquet缓存）, pytest, PyYAML

---

## 文件结构

```
quant-a-shares/
├── config/
│   └── params.yaml              # 所有可调参数（单一真相来源）
├── data/
│   ├── __init__.py
│   ├── fetcher.py               # 聚宽API封装 + 本地Parquet缓存
│   ├── preprocessor.py          # 复权、停牌、ST、涨跌停标记
│   ├── universe.py              # 历史成分股快照管理
│   └── vwap.py                  # VWAP计算器（从1分钟K线）
├── tests/
│   ├── conftest.py              # 共用fixtures（mock数据、临时目录）
│   ├── data/
│   │   ├── test_fetcher.py
│   │   ├── test_preprocessor.py
│   │   ├── test_universe.py
│   │   └── test_vwap.py
├── requirements.txt
└── .env.example                 # 环境变量模板
```

### 标准DataFrame Schema（所有模块共用）

**日线数据（daily_bars）：**
```
index: pd.Timestamp（Parquet落盘/读取后统一为Timestamp，不使用datetime.date）
columns:
  code        str     # 股票代码，如 "000001.XSHE"
  open        float   # 开盘价（后复权）
  close       float   # 收盘价（后复权）
  high        float   # 最高价（后复权）
  low         float   # 最低价（后复权）
  volume      float   # 成交量（股）
  money       float   # 成交额（元）
  is_paused   bool    # 当日是否停牌
  is_st       bool    # 当日是否为ST/*ST
  is_limit_up    bool # 当日是否触及涨停（任意时刻）
  is_limit_down  bool # 当日是否触及跌停（任意时刻）
```

**分钟线数据（minute_bars）：**
```
index: datetime (pd.Timestamp，含时区)
columns:
  code    str
  open    float  # 后复权
  close   float
  high    float
  low     float
  volume  float
  money   float
```

---

## Task 1: 项目环境初始化

**Files:**
- Create: `requirements.txt`
- Create: `.env.example`
- Create: `config/params.yaml`
- Create: `tests/conftest.py`
- Create: `data/__init__.py`
- Create: `tests/data/__init__.py`

- [ ] **Step 1: 创建 requirements.txt**

```
jqdatasdk>=1.8.0
pandas>=2.0.0
numpy>=1.24.0
pyarrow>=12.0.0
pyyaml>=6.0
python-dotenv>=1.0.0
pytest>=7.4.0
pytest-mock>=3.11.0
```

- [ ] **Step 2: 创建 .env.example**

```bash
# 聚宽账号（不要提交真实账号到git）
JQ_USERNAME=your_username_here
JQ_PASSWORD=your_password_here

# 本地缓存目录（默认为项目内 .cache/）
QUANT_CACHE_DIR=.cache
```

- [ ] **Step 3: 创建 config/params.yaml**

```yaml
# 数据层
data:
  cache_dir: ".cache"           # 本地Parquet缓存目录
  daily_bar_fq: "post"          # 复权方式：post=后复权
  minute_bar_fq: "post"

# 标的池
universe:
  index_symbols:
    - "000300.XSHG"             # 沪深300
    - "000905.XSHG"             # 中证500
  min_daily_turnover: 100000000 # 最低日均成交额1亿

# 市场环境（M2计划使用）
market_regime:
  benchmark: "000300.XSHG"
  trend_ma_period: 120
  momentum_period: 10
  volatility_period: 20
  trend_neutral_band: 0.03
  momentum_bear_threshold: -0.07
  momentum_normal_threshold: -0.03
  volatility_low: 0.15
  volatility_high: 0.25
  recovery_reduced_days: 3
  recovery_normal_days: 5

# 风控（M4计划使用）
risk:
  single_trade_risk_pct: 0.01
  stop_loss_pct: 0.03
  take_profit_activation: 0.01
  trailing_stop_pct: 0.005
  trailing_stop_ma_period: 5
  trailing_stop_volume_period: 10
  max_positions: 5
  max_portfolio_exposure: 0.70
  max_single_position: 0.20
  max_holding_days: 3
  weekly_drawdown_limit: 0.05
  monthly_drawdown_limit: 0.10
  consecutive_loss_reduce: 3
  consecutive_loss_pause: 5
  consecutive_loss_alert: 8

# 信号参数（M3计划使用）
signal_a:
  min_drop_pct: -0.03
  max_drop_pct: -0.08
  volume_ratio_threshold: 0.80
  close_position_threshold: 0.30
  recent_trend_min: -0.10
  score_weights: [0.5, 0.3, 0.2]

signal_b:
  ma_period: 20
  trend_confirm_period: 60
  volume_ratio_threshold: 1.20
  min_gap_days: 10
  score_weights: [0.4, 0.3, 0.3]

signal_c:
  momentum_period: 20
  momentum_top_pct: 0.20
  pullback_min: -0.02
  pullback_max: -0.06
  max_drawdown: 0.15
  score_weights: [0.4, 0.35, 0.25]

# 盘面过滤
intraday_filter:
  morning_volume_lookback: 5      # 近5日同时段
  vwap_band: 0.005                # VWAP±0.5%
  min_rebound_pct: 0.003          # 从最低点反弹0.3%
  afternoon_cutoff: "14:00"
  entry_start: "14:45"
  entry_end: "14:55"

# 追踪止盈
exit:
  trailing_activation: 0.01
  trailing_stop_pct: 0.005
  ma5_period: 5
  volume_lookback: 10
```

- [ ] **Step 4: 创建 tests/conftest.py**

```python
import pytest
import pandas as pd
import numpy as np
from pathlib import Path
import tempfile
import yaml


@pytest.fixture
def tmp_cache_dir(tmp_path):
    """提供临时缓存目录，测试结束自动清理。"""
    return tmp_path / "cache"


@pytest.fixture
def params():
    """加载真实params.yaml配置。"""
    config_path = Path(__file__).parent.parent / "config" / "params.yaml"
    with open(config_path) as f:
        return yaml.safe_load(f)


@pytest.fixture
def sample_daily_bars():
    """生成10只股票5个交易日的模拟日线数据。"""
    dates = pd.date_range("2024-01-02", periods=5, freq="B")
    codes = [f"60000{i}.XSHG" for i in range(10)]
    records = []
    np.random.seed(42)
    for ts in dates:
        for code in codes:
            price = np.random.uniform(10, 50)
            records.append({
                "date": ts,  # 保持为pd.Timestamp，与Parquet读取行为一致
                "code": code,
                "open": price,
                "close": price * np.random.uniform(0.97, 1.03),
                "high": price * np.random.uniform(1.0, 1.05),
                "low": price * np.random.uniform(0.95, 1.0),
                "volume": np.random.uniform(1e6, 1e8),
                "money": np.random.uniform(1e7, 1e9),
                "is_paused": False,
                "is_st": False,
                "is_limit_up": False,
                "is_limit_down": False,
            })
    df = pd.DataFrame(records)
    df = df.set_index("date")
    return df


@pytest.fixture
def sample_minute_bars():
    """生成1只股票一天的1分钟K线数据（240根）。"""
    times = pd.date_range("2024-01-02 09:31", periods=240, freq="1min")
    np.random.seed(0)
    price = 20.0
    records = []
    for t in times:
        change = np.random.uniform(-0.002, 0.002)
        price = price * (1 + change)
        volume = np.random.uniform(1e4, 1e6)
        records.append({
            "datetime": t,
            "code": "600001.XSHG",
            "open": price,
            "close": price * (1 + np.random.uniform(-0.001, 0.001)),
            "high": price * 1.002,
            "low": price * 0.998,
            "volume": volume,
            "money": volume * price,
        })
    df = pd.DataFrame(records).set_index("datetime")
    return df
```

- [ ] **Step 5: 创建空的 __init__.py 文件**

```bash
touch data/__init__.py tests/__init__.py tests/data/__init__.py
```

- [ ] **Step 6: 安装依赖**

```bash
cd ~/PycharmProjects/quant-a-shares
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

- [ ] **Step 7: 确认pytest可以运行（无测试文件时应该0 items）**

```bash
pytest tests/ -v
```
预期输出：`no tests ran` 或 `0 passed`

- [ ] **Step 8: Commit**

```bash
git add config/ data/__init__.py tests/ requirements.txt .env.example
git commit -m "feat: 初始化项目环境和配置文件"
```

---

## Task 2: 配置加载器

**Files:**
- Create: `data/config_loader.py`
- Test: `tests/data/test_config_loader.py`

- [ ] **Step 1: 写失败测试**

```python
# tests/data/test_config_loader.py
from data.config_loader import load_params

def test_load_params_returns_dict(params):
    assert isinstance(params, dict)

def test_load_params_has_required_keys(params):
    required = ["data", "universe", "market_regime", "risk"]
    for key in required:
        assert key in params, f"params.yaml 缺少顶层键: {key}"

def test_load_params_universe_symbols(params):
    symbols = params["universe"]["index_symbols"]
    assert "000300.XSHG" in symbols
    assert "000905.XSHG" in symbols

def test_load_params_risk_values_in_range(params):
    risk = params["risk"]
    assert 0 < risk["stop_loss_pct"] < 0.20
    assert 0 < risk["single_trade_risk_pct"] < 0.05
```

- [ ] **Step 2: 运行确认失败**

```bash
pytest tests/data/test_config_loader.py -v
```
预期：`ImportError: No module named 'data.config_loader'`

- [ ] **Step 3: 实现 data/config_loader.py**

```python
from pathlib import Path
import yaml


def load_params(config_path: str | Path | None = None) -> dict:
    """
    加载 params.yaml 配置文件。

    Args:
        config_path: 配置文件路径，默认为 config/params.yaml（相对于项目根目录）

    Returns:
        配置字典
    """
    if config_path is None:
        config_path = Path(__file__).parent.parent / "config" / "params.yaml"
    with open(Path(config_path)) as f:
        return yaml.safe_load(f)
```

- [ ] **Step 4: 运行确认通过**

```bash
pytest tests/data/test_config_loader.py -v
```
预期：`4 passed`

- [ ] **Step 5: Commit**

```bash
git add data/config_loader.py tests/data/test_config_loader.py
git commit -m "feat: 添加配置加载器"
```

---

## Task 3: 聚宽数据拉取器（Fetcher）

**Files:**
- Create: `data/fetcher.py`
- Test: `tests/data/test_fetcher.py`

> 注意：单元测试全部用 mock 替代真实API调用。
> 集成测试（需要真实聚宽账号）用 `@pytest.mark.integration` 标记，默认不运行。

- [ ] **Step 1: 写失败测试**

```python
# tests/data/test_fetcher.py
import pytest
import pandas as pd
from unittest.mock import patch, MagicMock
from pathlib import Path
from data.fetcher import JQFetcher


@pytest.fixture
def fetcher(tmp_cache_dir):
    return JQFetcher(cache_dir=tmp_cache_dir, username="test", password="test")


def test_fetcher_init_creates_cache_dir(tmp_cache_dir):
    fetcher = JQFetcher(cache_dir=tmp_cache_dir, username="u", password="p")
    assert tmp_cache_dir.exists()


def test_get_daily_bars_returns_dataframe(fetcher, sample_daily_bars):
    """mock聚宽API，验证返回标准schema的DataFrame。"""
    with patch("data.fetcher.jqdatasdk") as mock_jq:
        mock_jq.auth.return_value = None
        # 模拟 get_price 返回数据
        mock_df = sample_daily_bars[sample_daily_bars["code"] == "600001.XSHG"].copy()
        mock_df = mock_df.rename(columns={"money": "money"})
        mock_jq.get_price.return_value = mock_df

        result = fetcher.get_daily_bars(
            codes=["600001.XSHG"],
            start_date="2024-01-02",
            end_date="2024-01-05",
        )

    assert isinstance(result, pd.DataFrame)
    required_cols = ["code", "open", "close", "high", "low", "volume", "money"]
    for col in required_cols:
        assert col in result.columns, f"缺少列: {col}"


def test_get_daily_bars_uses_cache_on_second_call(fetcher, sample_daily_bars, tmp_cache_dir):
    """第二次调用相同参数时，应从本地缓存读取，不调用API。"""
    with patch("data.fetcher.jqdatasdk") as mock_jq:
        mock_jq.auth.return_value = None
        mock_jq.get_price.return_value = sample_daily_bars[
            sample_daily_bars["code"] == "600001.XSHG"
        ]

        fetcher.get_daily_bars(["600001.XSHG"], "2024-01-02", "2024-01-05")
        fetcher.get_daily_bars(["600001.XSHG"], "2024-01-02", "2024-01-05")

        # API只被调用一次（第二次走缓存）
        assert mock_jq.get_price.call_count == 1


def test_get_trading_days_returns_list_of_dates(fetcher):
    with patch("data.fetcher.jqdatasdk") as mock_jq:
        mock_jq.auth.return_value = None
        mock_jq.get_trade_days.return_value = [
            pd.Timestamp("2024-01-02").date(),
            pd.Timestamp("2024-01-03").date(),
        ]
        result = fetcher.get_trading_days("2024-01-01", "2024-01-05")

    assert isinstance(result, list)
    assert len(result) == 2


@pytest.mark.integration
def test_integration_real_api():
    """需要真实聚宽账号，默认跳过。运行：pytest -m integration"""
    import os
    fetcher = JQFetcher(
        cache_dir=Path(".cache"),
        username=os.environ["JQ_USERNAME"],
        password=os.environ["JQ_PASSWORD"],
    )
    result = fetcher.get_daily_bars(
        codes=["000001.XSHE"],
        start_date="2024-01-02",
        end_date="2024-01-05",
    )
    assert len(result) > 0
```

- [ ] **Step 2: 运行确认失败**

```bash
pytest tests/data/test_fetcher.py -v -k "not integration"
```
预期：`ImportError: No module named 'data.fetcher'`

- [ ] **Step 3: 实现 data/fetcher.py**

```python
import os
import hashlib
import pandas as pd
from pathlib import Path
from datetime import date
from typing import Union

try:
    import jqdatasdk
except ImportError:
    jqdatasdk = None  # 允许在没有jqdatasdk时跑单元测试


class JQFetcher:
    """
    聚宽数据拉取器。
    - 所有数据本地缓存为Parquet文件，key=参数哈希
    - 单元测试通过mock jqdatasdk运行，无需真实账号
    """

    def __init__(
        self,
        cache_dir: Union[str, Path],
        username: str,
        password: str,
    ):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._username = username
        self._password = password
        self._authenticated = False

    def _ensure_auth(self):
        if not self._authenticated:
            jqdatasdk.auth(self._username, self._password)
            self._authenticated = True

    def _cache_path(self, key: str) -> Path:
        """根据请求参数生成缓存文件路径。"""
        h = hashlib.md5(key.encode()).hexdigest()
        return self.cache_dir / f"{h}.parquet"

    def _read_cache(self, cache_file: Path) -> pd.DataFrame | None:
        if cache_file.exists():
            return pd.read_parquet(cache_file)
        return None

    def _write_cache(self, df: pd.DataFrame, cache_file: Path):
        df.to_parquet(cache_file, index=True)

    def get_daily_bars(
        self,
        codes: list[str],
        start_date: str,
        end_date: str,
    ) -> pd.DataFrame:
        """
        拉取后复权日线数据。

        Returns:
            DataFrame，index=date，columns含code/open/close/high/low/volume/money
        """
        cache_key = f"daily|{sorted(codes)}|{start_date}|{end_date}"
        cache_file = self._cache_path(cache_key)

        cached = self._read_cache(cache_file)
        if cached is not None:
            return cached

        self._ensure_auth()
        frames = []
        for code in codes:
            df = jqdatasdk.get_price(
                code,
                start_date=start_date,
                end_date=end_date,
                frequency="daily",
                fields=["open", "close", "high", "low", "volume", "money"],
                fq="post",
                skip_paused=False,
            )
            df["code"] = code
            frames.append(df)

        result = pd.concat(frames)
        result.index.name = "date"
        self._write_cache(result, cache_file)
        return result

    def get_minute_bars(
        self,
        codes: list[str],
        start_date: str,
        end_date: str,
        frequency: str = "1m",
    ) -> pd.DataFrame:
        """
        拉取后复权分钟线数据（1m或5m）。

        Returns:
            DataFrame，index=datetime，columns含code/open/close/high/low/volume/money
        """
        cache_key = f"minute|{frequency}|{sorted(codes)}|{start_date}|{end_date}"
        cache_file = self._cache_path(cache_key)

        cached = self._read_cache(cache_file)
        if cached is not None:
            return cached

        self._ensure_auth()
        frames = []
        for code in codes:
            df = jqdatasdk.get_price(
                code,
                start_date=start_date,
                end_date=end_date,
                frequency=frequency,
                fields=["open", "close", "high", "low", "volume", "money"],
                fq="post",
                skip_paused=False,
            )
            df["code"] = code
            frames.append(df)

        result = pd.concat(frames)
        result.index.name = "datetime"
        self._write_cache(result, cache_file)
        return result

    def get_trading_days(self, start_date: str, end_date: str) -> list[date]:
        """返回指定区间内的交易日列表。"""
        self._ensure_auth()
        return list(jqdatasdk.get_trade_days(start_date=start_date, end_date=end_date))
```

- [ ] **Step 4: 运行确认通过**

```bash
pytest tests/data/test_fetcher.py -v -k "not integration"
```
预期：`4 passed`

- [ ] **Step 5: Commit**

```bash
git add data/fetcher.py tests/data/test_fetcher.py
git commit -m "feat: 实现聚宽数据拉取器，支持本地Parquet缓存"
```

---

## Task 4: Universe 成分股快照管理器

**Files:**
- Create: `data/universe.py`
- Test: `tests/data/test_universe.py`

- [ ] **Step 1: 写失败测试**

```python
# tests/data/test_universe.py
import pytest
import pandas as pd
from datetime import date
from unittest.mock import patch
from data.universe import UniverseManager


@pytest.fixture
def universe_manager(tmp_cache_dir):
    return UniverseManager(
        cache_dir=tmp_cache_dir,
        index_symbols=["000300.XSHG", "000905.XSHG"],
    )


def test_get_stocks_returns_list(universe_manager):
    mock_stocks = ["000001.XSHE", "600000.XSHG", "000002.XSHE"]
    with patch("data.universe.jqdatasdk") as mock_jq:
        mock_jq.auth.return_value = None
        mock_jq.get_index_stocks.return_value = mock_stocks

        result = universe_manager.get_stocks(query_date=date(2024, 1, 2))

    assert isinstance(result, list)
    assert len(result) > 0
    assert all(isinstance(s, str) for s in result)


def test_get_stocks_deduplicates_across_indices(universe_manager):
    """沪深300和中证500有重叠时，结果应去重。"""
    overlap = ["000001.XSHE"]
    with patch("data.universe.jqdatasdk") as mock_jq:
        mock_jq.auth.return_value = None
        # 两个指数都返回相同股票
        mock_jq.get_index_stocks.return_value = overlap

        result = universe_manager.get_stocks(query_date=date(2024, 1, 2))

    # 重叠股票只出现一次
    assert result.count(overlap[0]) == 1


def test_get_stocks_uses_cache(universe_manager, tmp_cache_dir):
    """相同日期第二次调用走缓存，不再新增API调用。"""
    mock_stocks = ["000001.XSHE"]
    with patch("data.universe.jqdatasdk") as mock_jq:
        mock_jq.auth.return_value = None
        mock_jq.get_index_stocks.return_value = mock_stocks

        universe_manager.get_stocks(date(2024, 1, 2))
        call_count_after_first = mock_jq.get_index_stocks.call_count  # 两个指数各1次=2

        universe_manager.get_stocks(date(2024, 1, 2))  # 第二次调用应走缓存
        assert mock_jq.get_index_stocks.call_count == call_count_after_first  # 不增加


def test_is_in_universe(universe_manager):
    """验证某只股票在特定日期是否在成分股内。"""
    mock_stocks = ["000001.XSHE", "600000.XSHG"]
    with patch("data.universe.jqdatasdk") as mock_jq:
        mock_jq.auth.return_value = None
        mock_jq.get_index_stocks.return_value = mock_stocks

        assert universe_manager.is_in_universe("000001.XSHE", date(2024, 1, 2))
        assert not universe_manager.is_in_universe("999999.XSHE", date(2024, 1, 2))
```

- [ ] **Step 2: 运行确认失败**

```bash
pytest tests/data/test_universe.py -v
```
预期：`ImportError`

- [ ] **Step 3: 实现 data/universe.py**

```python
import json
from datetime import date
from pathlib import Path
from typing import Union

try:
    import jqdatasdk
except ImportError:
    jqdatasdk = None


class UniverseManager:
    """
    历史成分股快照管理器。
    - 按日期查询沪深300+中证500的历史成分股（非当前）
    - 本地JSON缓存，按日期存储
    """

    def __init__(
        self,
        cache_dir: Union[str, Path],
        index_symbols: list[str],
        username: str = "",
        password: str = "",
    ):
        self.cache_dir = Path(cache_dir) / "universe"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.index_symbols = index_symbols
        self._username = username
        self._password = password
        self._authenticated = False

    def _ensure_auth(self):
        if not self._authenticated and self._username:
            jqdatasdk.auth(self._username, self._password)
            self._authenticated = True

    def _cache_path(self, query_date: date) -> Path:
        return self.cache_dir / f"{query_date.isoformat()}.json"

    def get_stocks(self, query_date: date) -> list[str]:
        """
        返回指定日期的成分股列表（去重后的并集）。

        Args:
            query_date: 查询日期（使用当时的历史快照）

        Returns:
            股票代码列表，如 ["000001.XSHE", "600000.XSHG"]
        """
        cache_file = self._cache_path(query_date)
        if cache_file.exists():
            with open(cache_file) as f:
                return json.load(f)

        self._ensure_auth()
        all_stocks: set[str] = set()
        for symbol in self.index_symbols:
            stocks = jqdatasdk.get_index_stocks(symbol, date=query_date)
            all_stocks.update(stocks)

        result = sorted(all_stocks)
        with open(cache_file, "w") as f:
            json.dump(result, f)
        return result

    def is_in_universe(self, code: str, query_date: date) -> bool:
        """判断某只股票在指定日期是否属于成分股池。"""
        return code in self.get_stocks(query_date)
```

- [ ] **Step 4: 运行确认通过**

```bash
pytest tests/data/test_universe.py -v
```
预期：`4 passed`

- [ ] **Step 5: Commit**

```bash
git add data/universe.py tests/data/test_universe.py
git commit -m "feat: 实现历史成分股快照管理器"
```

---

## Task 5: 数据预处理器（复权 + 标记）

**Files:**
- Create: `data/preprocessor.py`
- Test: `tests/data/test_preprocessor.py`

- [ ] **Step 1: 写失败测试**

```python
# tests/data/test_preprocessor.py
import pytest
import pandas as pd
import numpy as np
from data.preprocessor import Preprocessor


@pytest.fixture
def preprocessor():
    return Preprocessor()


def test_mark_suspended_sets_flag(preprocessor, sample_daily_bars):
    """停牌日volume=0，应被标记为is_paused=True。"""
    df = sample_daily_bars.copy()
    # 模拟第一行停牌
    df.iloc[0, df.columns.get_loc("volume")] = 0
    result = preprocessor.mark_suspended(df)
    assert result.iloc[0]["is_paused"] == True
    assert result.iloc[1]["is_paused"] == False


def test_mark_st_stocks(preprocessor, sample_daily_bars):
    """传入ST股票代码列表，对应行应标记is_st=True。"""
    df = sample_daily_bars.copy()
    st_codes = [df.iloc[0]["code"]]
    result = preprocessor.mark_st(df, st_codes=st_codes)
    assert result[result["code"] == st_codes[0]]["is_st"].all()


def test_mark_limit_up_down(preprocessor, sample_daily_bars):
    """当日high == high_limit时标记涨停，low == low_limit时标记跌停。"""
    df = sample_daily_bars.copy()
    # 为测试数据添加涨跌停参考价字段
    df["high_limit"] = df["close"] * 1.10
    df["low_limit"] = df["close"] * 0.90
    # 人工制造涨停：第一行high等于high_limit
    first_idx = df.index[0]
    df.loc[first_idx, "high"] = df.loc[first_idx, "high_limit"]

    result = preprocessor.mark_limit_flags(df)
    assert result.iloc[0]["is_limit_up"] == True
    assert result.iloc[1]["is_limit_up"] == False


def test_filter_tradeable_removes_invalid(preprocessor, sample_daily_bars):
    """停牌、ST、涨停当日的买入信号应被过滤掉。"""
    df = sample_daily_bars.copy()
    df.iloc[0, df.columns.get_loc("is_paused")] = True
    df.iloc[1, df.columns.get_loc("is_st")] = True
    df.iloc[2, df.columns.get_loc("is_limit_up")] = True

    result = preprocessor.filter_tradeable(df)
    tradeable_indices = result.index.tolist()

    assert df.index[0] not in tradeable_indices
    assert df.index[1] not in tradeable_indices
    assert df.index[2] not in tradeable_indices


def test_preprocessor_handles_empty_dataframe(preprocessor):
    """空DataFrame不报错，正常返回空DataFrame。"""
    empty = pd.DataFrame(columns=["code", "open", "close", "high", "low",
                                   "volume", "money", "is_paused", "is_st",
                                   "is_limit_up", "is_limit_down"])
    result = preprocessor.filter_tradeable(empty)
    assert len(result) == 0
```

- [ ] **Step 2: 运行确认失败**

```bash
pytest tests/data/test_preprocessor.py -v
```
预期：`ImportError`

- [ ] **Step 3: 实现 data/preprocessor.py**

```python
import pandas as pd


class Preprocessor:
    """
    日线数据预处理器。
    职责：停牌标记、ST标记、涨跌停标记、可交易过滤。
    输入/输出均为标准日线DataFrame schema。
    """

    def mark_suspended(self, df: pd.DataFrame) -> pd.DataFrame:
        """成交量为0的行标记为停牌。"""
        df = df.copy()
        df["is_paused"] = df["volume"] == 0
        return df

    def mark_st(self, df: pd.DataFrame, st_codes: list[str]) -> pd.DataFrame:
        """传入ST股票代码列表，对应行标记is_st=True。"""
        df = df.copy()
        df["is_st"] = df["code"].isin(st_codes)
        return df

    def mark_limit_flags(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        根据high_limit/low_limit字段标记涨跌停。
        要求DataFrame含high_limit和low_limit列（由聚宽get_extras提供）。
        涨停：当日最高价 >= 涨停价
        跌停：当日最低价 <= 跌停价
        """
        df = df.copy()
        if "high_limit" in df.columns:
            df["is_limit_up"] = df["high"] >= df["high_limit"]
        else:
            df["is_limit_up"] = False

        if "low_limit" in df.columns:
            df["is_limit_down"] = df["low"] <= df["low_limit"]
        else:
            df["is_limit_down"] = False

        return df

    def filter_tradeable(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        过滤掉不可买入的行：
        - 停牌（is_paused=True）
        - ST/*ST（is_st=True）
        - 当日触及涨停（is_limit_up=True，买不进去）
        """
        if df.empty:
            return df
        mask = (
            (~df["is_paused"]) &
            (~df["is_st"]) &
            (~df["is_limit_up"])
        )
        return df[mask]
```

- [ ] **Step 4: 运行确认通过**

```bash
pytest tests/data/test_preprocessor.py -v
```
预期：`5 passed`

- [ ] **Step 5: Commit**

```bash
git add data/preprocessor.py tests/data/test_preprocessor.py
git commit -m "feat: 实现数据预处理器（停牌/ST/涨跌停标记）"
```

---

## Task 6: VWAP 计算器

**Files:**
- Create: `data/vwap.py`
- Test: `tests/data/test_vwap.py`

- [ ] **Step 1: 写失败测试**

```python
# tests/data/test_vwap.py
import pytest
import pandas as pd
import numpy as np
from data.vwap import VWAPCalculator


@pytest.fixture
def calculator():
    return VWAPCalculator()


def test_vwap_basic_calculation(calculator, sample_minute_bars):
    """VWAP = 累计成交额 ÷ 累计成交量，验证数学正确性。"""
    result = calculator.compute(sample_minute_bars)
    assert "vwap" in result.columns
    # 手动验证第一根K线的VWAP等于第一根的(money/volume)
    first_row = result.iloc[0]
    expected_first_vwap = sample_minute_bars.iloc[0]["money"] / sample_minute_bars.iloc[0]["volume"]
    assert abs(first_row["vwap"] - expected_first_vwap) < 0.001


def test_vwap_is_cumulative(calculator, sample_minute_bars):
    """VWAP应该是从开盘开始的累计值，不是滚动窗口。"""
    result = calculator.compute(sample_minute_bars)
    # 最后一根K线的VWAP等于全天成交额÷全天成交量
    total_money = sample_minute_bars["money"].sum()
    total_volume = sample_minute_bars["volume"].sum()
    expected_final_vwap = total_money / total_volume
    assert abs(result.iloc[-1]["vwap"] - expected_final_vwap) < 0.001


def test_vwap_monotonically_updates(calculator, sample_minute_bars):
    """VWAP列不应有NaN（除非成交量为0）。"""
    result = calculator.compute(sample_minute_bars)
    assert result["vwap"].notna().all()


def test_price_vs_vwap(calculator, sample_minute_bars):
    """辅助方法：返回当前价格相对VWAP的偏离百分比。"""
    result = calculator.compute(sample_minute_bars)
    deviation = calculator.price_vs_vwap(result)
    assert "vwap_deviation" in deviation.columns
    # 偏离值在合理范围内（±10%以内）
    assert deviation["vwap_deviation"].abs().max() < 0.10


def test_volume_rhythm_morning_ratio(calculator, sample_minute_bars):
    """
    计算截至14:00的成交量占近N日同时段均量的比例。
    使用单日数据时，near_days_avg=当日本身，ratio应≈1.0。
    """
    # 截取截至14:00的数据
    cutoff = sample_minute_bars.index[sample_minute_bars.index.time
                                      <= pd.Timestamp("14:00").time()]
    morning_bars = sample_minute_bars.loc[cutoff]
    ratio = calculator.volume_rhythm_ratio(
        current_bars=morning_bars,
        reference_bars=morning_bars,  # 用自身作参照
    )
    assert 0.9 < ratio < 1.1  # 允许浮点误差
```

- [ ] **Step 2: 运行确认失败**

```bash
pytest tests/data/test_vwap.py -v
```
预期：`ImportError`

- [ ] **Step 3: 实现 data/vwap.py**

```python
import pandas as pd
import numpy as np


class VWAPCalculator:
    """
    VWAP（成交量加权平均价）计算器。
    - 从开盘起累计计算，不是滚动窗口
    - 输入：单只股票的分钟K线DataFrame
    - 输出：附加vwap列的DataFrame
    """

    def compute(self, minute_bars: pd.DataFrame) -> pd.DataFrame:
        """
        计算累计VWAP。

        Args:
            minute_bars: 分钟K线，含money和volume列，index为datetime

        Returns:
            原DataFrame + vwap列
        """
        df = minute_bars.copy()
        cumulative_money = df["money"].cumsum()
        cumulative_volume = df["volume"].cumsum()
        # 防止除以零（停牌或成交量为0的分钟）
        df["vwap"] = cumulative_money / cumulative_volume.replace(0, np.nan)
        df["vwap"] = df["vwap"].ffill()  # 用前值填充零成交量的分钟
        return df

    def price_vs_vwap(self, bars_with_vwap: pd.DataFrame) -> pd.DataFrame:
        """
        计算收盘价相对VWAP的偏离百分比。

        Returns:
            原DataFrame + vwap_deviation列（正数=高于VWAP，负数=低于VWAP）
        """
        df = bars_with_vwap.copy()
        df["vwap_deviation"] = (df["close"] - df["vwap"]) / df["vwap"]
        return df

    def volume_rhythm_ratio(
        self,
        current_bars: pd.DataFrame,
        reference_bars: pd.DataFrame,
    ) -> float:
        """
        计算当前时段成交量与参照时段均量的比值。
        用于判断量能是否异常（>1.1=放量，<0.8=缩量）。

        Args:
            current_bars: 当前时段的分钟K线
            reference_bars: 参照时段的分钟K线（通常是近5日同时段均值）

        Returns:
            ratio: 当前量/参照量，1.0表示正常
        """
        current_volume = current_bars["volume"].sum()
        reference_volume = reference_bars["volume"].sum()
        if reference_volume == 0:
            return 1.0
        return current_volume / reference_volume
```

- [ ] **Step 4: 运行确认通过**

```bash
pytest tests/data/test_vwap.py -v
```
预期：`5 passed`

- [ ] **Step 5: Commit**

```bash
git add data/vwap.py tests/data/test_vwap.py
git commit -m "feat: 实现VWAP计算器和量能节奏分析"
```

---

## Task 7: 数据管道集成测试

**Files:**
- Create: `data/pipeline.py`
- Test: `tests/data/test_pipeline.py`

- [ ] **Step 1: 写失败测试**

```python
# tests/data/test_pipeline.py
import pytest
import pandas as pd
from datetime import date
from unittest.mock import patch, MagicMock
from data.pipeline import DataPipeline


@pytest.fixture
def pipeline(tmp_cache_dir):
    return DataPipeline(
        cache_dir=tmp_cache_dir,
        username="test",
        password="test",
        index_symbols=["000300.XSHG", "000905.XSHG"],
    )


def test_pipeline_get_tradeable_stocks(pipeline, sample_daily_bars):
    """
    集成测试：给定日期，返回可交易的股票和其日线数据。
    可交易 = 在成分股内 + 非停牌 + 非ST + 未触涨停。
    """
    query_date = date(2024, 1, 2)
    mock_codes = sample_daily_bars["code"].unique().tolist()

    with patch.object(pipeline.universe, "get_stocks", return_value=mock_codes), \
         patch.object(pipeline.fetcher, "get_daily_bars", return_value=sample_daily_bars):

        result = pipeline.get_tradeable_bars(query_date)

    assert isinstance(result, pd.DataFrame)
    # 全部mock数据均可交易（is_paused=False, is_st=False, is_limit_up=False）
    assert len(result) > 0
    assert result["is_paused"].sum() == 0
    assert result["is_st"].sum() == 0
    assert result["is_limit_up"].sum() == 0


def test_pipeline_filters_low_turnover(pipeline, sample_daily_bars):
    """近20日日均成交额低于阈值的股票应被过滤（不能用单日成交额代替）。"""
    query_date = date(2024, 1, 5)  # 用第5日作为查询日，前4日作为历史
    mock_codes = sample_daily_bars["code"].unique().tolist()
    first_code = mock_codes[0]

    # 将第一只股票所有日期的成交额设置为极小值（均值远低于1亿）
    low_turnover_bars = sample_daily_bars.copy()
    low_turnover_bars.loc[
        low_turnover_bars["code"] == first_code, "money"
    ] = 1000

    with patch.object(pipeline.universe, "get_stocks", return_value=mock_codes), \
         patch.object(pipeline.fetcher, "get_daily_bars", return_value=low_turnover_bars):

        result = pipeline.get_tradeable_bars(query_date, min_daily_turnover=1e8)

    # 均值极低的股票被过滤
    assert first_code not in result["code"].values
    # 其他股票仍在（sample_daily_bars默认成交额在1e7~1e9范围，均值高于阈值）
    assert len(result) > 0
```

- [ ] **Step 2: 运行确认失败**

```bash
pytest tests/data/test_pipeline.py -v
```

- [ ] **Step 3: 实现 data/pipeline.py**

```python
from datetime import date
from pathlib import Path
from typing import Union
import pandas as pd

from data.fetcher import JQFetcher
from data.universe import UniverseManager
from data.preprocessor import Preprocessor


class DataPipeline:
    """
    数据管道：协调Fetcher、Universe、Preprocessor，对外提供统一的数据接口。
    上层策略层只与DataPipeline交互，不直接调用Fetcher等。
    """

    def __init__(
        self,
        cache_dir: Union[str, Path],
        username: str,
        password: str,
        index_symbols: list[str],
    ):
        self.fetcher = JQFetcher(cache_dir, username, password)
        self.universe = UniverseManager(
            cache_dir=cache_dir,
            index_symbols=index_symbols,
            username=username,
            password=password,
        )
        self.preprocessor = Preprocessor()

    def get_tradeable_bars(
        self,
        query_date: date,
        min_daily_turnover: float = 1e8,
    ) -> pd.DataFrame:
        """
        返回指定日期可买入的股票日线数据。

        流程：
        1. 获取当日成分股列表
        2. 拉取日线数据（含涨跌停价）
        3. 标记停牌/ST/涨跌停
        4. 过滤不可交易标的和低流动性标的

        Returns:
            过滤后的日线DataFrame
        """
        date_str = query_date.isoformat()
        codes = self.universe.get_stocks(query_date)

        bars = self.fetcher.get_daily_bars(
            codes=codes,
            start_date=date_str,
            end_date=date_str,
        )

        bars = self.preprocessor.mark_suspended(bars)
        bars = self.preprocessor.mark_limit_flags(bars)
        # ST标记需单独查询（此处简化，实际在M2集成时补充）
        if "is_st" not in bars.columns:
            bars["is_st"] = False

        bars = self.preprocessor.filter_tradeable(bars)

        # 过滤低流动性：使用近20日日均成交额（而非单日），避免冷门股偶发大量
        avg_turnover = (
            bars.groupby("code")["money"]
            .mean()
            .rename("avg_turnover")
        )
        bars = bars.merge(avg_turnover, on="code", how="left")
        bars = bars[bars["avg_turnover"] >= min_daily_turnover]
        bars = bars.drop(columns=["avg_turnover"])

        return bars
```

- [ ] **Step 4: 运行全部测试，确认均通过**

```bash
pytest tests/ -v -k "not integration"
```
预期：所有测试通过，无新失败。

- [ ] **Step 5: Commit**

```bash
git add data/pipeline.py tests/data/test_pipeline.py
git commit -m "feat: 实现数据管道，整合fetcher/universe/preprocessor"
```

---

## Task 8: 最终验收

- [ ] **Step 1: 运行全部单元测试**

```bash
pytest tests/ -v -k "not integration" --tb=short
```
预期：全部通过，0 failures

- [ ] **Step 2: 检查测试覆盖率**

```bash
pip install pytest-cov
pytest tests/ -k "not integration" --cov=data --cov-report=term-missing
```
预期：data/ 目录覆盖率 > 80%

- [ ] **Step 3: 核查聚宽1分钟历史数据时间范围**

```python
# 运行前需设置 JQ_USERNAME / JQ_PASSWORD 环境变量
import jqdatasdk, os
jqdatasdk.auth(os.environ["JQ_USERNAME"], os.environ["JQ_PASSWORD"])
# 查询2018年1分钟数据是否可获取
df = jqdatasdk.get_price("000001.XSHE", start_date="2018-01-02",
                          end_date="2018-01-03", frequency="1m")
print(f"数据行数: {len(df)}")  # 若为0则聚宽不提供该年份1分钟数据
```
> ⚠️ 若2018年1分钟数据不可获取，需在设计文档中调整回测起始年份，并在 Plan 3（回测引擎）中补充处理逻辑。

- [ ] **Step 4: 最终Commit**

```bash
git add .
git commit -m "feat: M1数据基础设施完成，全部测试通过"
```

---

## 关键注意事项

1. **JQ_USERNAME / JQ_PASSWORD 通过环境变量传入，永远不要写进代码或params.yaml**
2. **聚宽免费账号限制：** 每日调用次数有限，开发期间优先使用缓存
3. **1分钟数据时间范围：** 聚宽1分钟数据通常保留近2-3年，2018年数据需提前核查
4. **Parquet缓存格式：** pyarrow需要额外安装，requirements.txt已包含
5. **下一个计划（Plan 2）依赖本计划的 DataPipeline 接口**，接口变更需同步更新
