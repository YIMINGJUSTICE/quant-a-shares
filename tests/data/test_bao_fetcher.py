# tests/data/test_bao_fetcher.py
"""BaoFetcher 单元测试。所有测试使用 monkeypatch，不需要网络。"""
import pytest
import pandas as pd
from datetime import date

from data.bao_fetcher import BaoFetcher, _parse_daily_bars


@pytest.fixture
def tmp_fetcher(tmp_path):
    return BaoFetcher(cache_dir=str(tmp_path / "cache"))


@pytest.fixture
def raw_baostock_rows():
    return [
        {
            "date": "2022-01-04", "code": "sh.600000",
            "open": "7.23", "high": "7.35", "low": "7.18", "close": "7.30",
            "preclose": "7.20", "volume": "85000000", "amount": "620000000",
            "turn": "1.23", "pctChg": "1.39", "tradestatus": "1", "isST": "0",
        },
        {
            "date": "2022-01-04", "code": "sz.000001",
            "open": "15.10", "high": "15.50", "low": "15.00", "close": "15.40",
            "preclose": "15.10", "volume": "120000000", "amount": "1800000000",
            "turn": "3.50", "pctChg": "1.99", "tradestatus": "1", "isST": "0",
        },
    ]


def test_parse_daily_bars_types(raw_baostock_rows):
    """_parse_daily_bars 应正确转换所有字段类型。"""
    df = _parse_daily_bars(raw_baostock_rows)
    assert df.dtypes["open"] == float
    assert df.dtypes["pctChg"] == float
    assert df.dtypes["turn"] == float
    assert df.dtypes["volume"] == float
    assert df.dtypes["amount"] == float
    assert df.dtypes["tradestatus"] == object
    assert df.dtypes["isST"] == object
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


def test_get_all_a_shares_filters_bj(tmp_fetcher, monkeypatch):
    """get_all_a_shares 应过滤北交所(bj.)代码，只返回 sh./sz.。"""
    import baostock as bs

    mock_rows = [
        {"code": "sh.600000", "tradeStatus": "1", "type": "1"},
        {"code": "sz.000001", "tradeStatus": "1", "type": "1"},
        {"code": "bj.430047", "tradeStatus": "1", "type": "1"},
    ]

    class MockResult:
        error_code = "0"
        error_msg = ""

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


def test_get_daily_bars_uses_cache(tmp_fetcher, raw_baostock_rows, monkeypatch):
    """第二次调用应读缓存，不再调用网络。"""
    import baostock as bs

    call_count = {"n": 0}

    class MockResult:
        error_code = "0"
        error_msg = ""

        def get_data(self):
            call_count["n"] += 1
            return pd.DataFrame(raw_baostock_rows)

    monkeypatch.setattr(bs, "query_history_k_data_plus", lambda *a, **kw: MockResult())
    monkeypatch.setattr(bs, "login", lambda: None)
    monkeypatch.setattr(bs, "logout", lambda: None)

    codes = ["sh.600000", "sz.000001"]
    df1 = tmp_fetcher.get_daily_bars(codes, "2022-01-04", "2022-01-04")
    count_after_first = call_count["n"]
    assert count_after_first > 0, "网络调用应至少执行一次（首次拉取）"
    df2 = tmp_fetcher.get_daily_bars(codes, "2022-01-04", "2022-01-04")
    assert call_count["n"] == count_after_first
    assert len(df1) == len(df2)
    assert list(df1.columns) == list(df2.columns)


def test_get_daily_bars_empty_codes(tmp_fetcher, monkeypatch):
    """空 codes 列表应返回空 DataFrame，不报错。"""
    import baostock as bs
    monkeypatch.setattr(bs, "login", lambda: None)
    monkeypatch.setattr(bs, "logout", lambda: None)
    monkeypatch.setattr(bs, "query_history_k_data_plus",
                        lambda *a, **kw: type("R", (), {"error_code": "0", "error_msg": "", "get_data": lambda s: pd.DataFrame()})())

    df = tmp_fetcher.get_daily_bars([], "2022-01-01", "2022-12-31")
    assert isinstance(df, pd.DataFrame)
    assert len(df) == 0
