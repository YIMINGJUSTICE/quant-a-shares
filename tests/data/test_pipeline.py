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
    assert len(result) > 0
    assert result["is_paused"].sum() == 0
    assert result["is_st"].sum() == 0
    assert result["is_limit_up"].sum() == 0


def test_pipeline_filters_low_turnover(pipeline, sample_daily_bars):
    """近20日日均成交额低于阈值的股票应被过滤（不能用单日成交额代替）。"""
    query_date = date(2024, 1, 5)
    mock_codes = sample_daily_bars["code"].unique().tolist()
    first_code = mock_codes[0]

    low_turnover_bars = sample_daily_bars.copy()
    low_turnover_bars.loc[
        low_turnover_bars["code"] == first_code, "money"
    ] = 1000

    with patch.object(pipeline.universe, "get_stocks", return_value=mock_codes), \
         patch.object(pipeline.fetcher, "get_daily_bars", return_value=low_turnover_bars):

        result = pipeline.get_tradeable_bars(query_date, min_daily_turnover=1e8)

    assert first_code not in result["code"].values
    assert len(result) > 0
