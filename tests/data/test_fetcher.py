import os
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
        mock_df = sample_daily_bars[sample_daily_bars["code"] == "600001.XSHG"].copy()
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
        call_count_after_first = mock_jq.get_price.call_count
        fetcher.get_daily_bars(["600001.XSHG"], "2024-01-02", "2024-01-05")

        # API调用次数不变（第二次走缓存）
        assert mock_jq.get_price.call_count == call_count_after_first


def test_get_daily_bars_empty_codes_returns_empty_df(fetcher):
    """空codes列表应返回空DataFrame，不调用API。"""
    with patch("data.fetcher.jqdatasdk") as mock_jq:
        result = fetcher.get_daily_bars([], "2024-01-02", "2024-01-05")

    assert isinstance(result, pd.DataFrame)
    assert len(result) == 0
    # 不应调用auth和get_price
    mock_jq.auth.assert_not_called()
    mock_jq.get_price.assert_not_called()


def test_get_minute_bars_empty_codes_returns_empty_df(fetcher):
    """空codes列表应返回空DataFrame，不调用API。"""
    with patch("data.fetcher.jqdatasdk") as mock_jq:
        result = fetcher.get_minute_bars([], "2024-01-02", "2024-01-05", frequency="1m")

    assert isinstance(result, pd.DataFrame)
    assert len(result) == 0
    # 不应调用auth和get_price
    mock_jq.auth.assert_not_called()
    mock_jq.get_price.assert_not_called()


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
@pytest.mark.skipif(
    not (os.environ.get("JQ_USERNAME") and os.environ.get("JQ_PASSWORD")),
    reason="需要 JQ_USERNAME / JQ_PASSWORD 环境变量，运行：pytest -m integration",
)
def test_integration_real_api():
    """需要真实聚宽账号，默认跳过。设置 JQ_USERNAME/JQ_PASSWORD 后运行：pytest -m integration"""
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
