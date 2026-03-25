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
    df["high_limit"] = df["close"] * 1.10
    df["low_limit"] = df["close"] * 0.90
    # 修改第一行的high为涨停价
    df.iloc[0, df.columns.get_loc("high")] = df.iloc[0]["high_limit"]

    result = preprocessor.mark_limit_flags(df)
    assert result.iloc[0]["is_limit_up"] == True
    assert result.iloc[1]["is_limit_up"] == False


def test_filter_tradeable_removes_invalid(preprocessor, sample_daily_bars):
    """停牌、ST、涨停当日的买入信号应被过滤掉。"""
    df = sample_daily_bars.copy()

    # 添加row_id用于识别被过滤的行
    df = df.reset_index()
    df["row_id"] = range(len(df))
    df = df.set_index("date")

    row_ids_to_filter = [df.iloc[0]["row_id"], df.iloc[1]["row_id"], df.iloc[2]["row_id"]]

    df.iloc[0, df.columns.get_loc("is_paused")] = True
    df.iloc[1, df.columns.get_loc("is_st")] = True
    df.iloc[2, df.columns.get_loc("is_limit_up")] = True

    result = preprocessor.filter_tradeable(df)
    result_row_ids = set(result["row_id"].values)

    # 验证三条被标记的行都被过滤掉了
    assert row_ids_to_filter[0] not in result_row_ids
    assert row_ids_to_filter[1] not in result_row_ids
    assert row_ids_to_filter[2] not in result_row_ids


def test_preprocessor_handles_empty_dataframe(preprocessor):
    """空DataFrame不报错，正常返回空DataFrame。"""
    empty = pd.DataFrame(columns=["code", "open", "close", "high", "low",
                                   "volume", "money", "is_paused", "is_st",
                                   "is_limit_up", "is_limit_down"])
    result = preprocessor.filter_tradeable(empty)
    assert len(result) == 0


def test_filter_tradeable_raises_on_missing_columns(preprocessor):
    """缺少必要标记列时，应抛出描述性 ValueError。"""
    df_no_flags = pd.DataFrame({
        "code": ["000001.XSHE"],
        "close": [10.0],
    })
    with pytest.raises(ValueError, match="缺少必要列"):
        preprocessor.filter_tradeable(df_no_flags)
