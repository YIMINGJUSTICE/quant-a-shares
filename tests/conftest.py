import pytest
import pandas as pd
import numpy as np
from pathlib import Path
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
