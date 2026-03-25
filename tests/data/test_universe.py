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
        mock_jq.get_index_stocks.return_value = overlap

        result = universe_manager.get_stocks(query_date=date(2024, 1, 2))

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
