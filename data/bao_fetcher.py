# data/bao_fetcher.py
"""BaoStock 数据拉取器。

BaoStock 所有字段返回字符串，_parse_daily_bars 负责类型转换。
代码格式：sh.600000（沪市）/ sz.000001（深市），北交所(bj.)在获取股票列表时过滤。
"""
from __future__ import annotations

import hashlib
import json
import warnings
from datetime import date
from pathlib import Path
from typing import List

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
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0).astype(float)
    return df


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

    def get_all_a_shares(self, date: str) -> List[str]:
        """
        返回该日期全部A股代码（仅沪深，过滤北交所 bj. 前缀）。
        使用简单日期缓存，同一天重复调用只拉一次网络。
        """
        cache_path = self._cache_dir / f"universe_{date}.json"
        if cache_path.exists():
            return json.loads(cache_path.read_text())

        import baostock as bs
        bs.login()
        try:
            rs = bs.query_stock_basic(type_="1", industry="")
            if rs.error_code != "0":
                raise RuntimeError(f"BaoStock 请求失败: {rs.error_msg} (code={rs.error_code})")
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
            if rs.error_code != "0":
                raise RuntimeError(f"BaoStock 请求失败: {rs.error_msg} (code={rs.error_code})")
            df = rs.get_data()
        finally:
            bs.logout()

        trading_days = sorted(df["date"].tolist())
        cache_path.write_text(json.dumps(trading_days))
        return [date.fromisoformat(d) for d in trading_days]

    def get_index_bars(self, symbol: str, start: str, end: str) -> pd.DataFrame:
        """
        拉取指数日线数据，优先读本地缓存，缓存不存在时通过 akshare 拉取。

        Args:
            symbol: BaoStock 格式的指数代码，如 "sh.000001" / "sh.000300"
            start:  开始日期 "YYYY-MM-DD"
            end:    结束日期 "YYYY-MM-DD"

        Returns:
            DataFrame，列：date(datetime64), close(float)
        """
        cache_path = self._cache_dir / f"index_{symbol.replace('.', '_')}_{start}_{end}.pkl"
        if cache_path.exists():
            return pd.read_pickle(cache_path)

        import akshare as ak

        # 将 sh.000001 → sh000001（akshare 格式）
        ak_symbol = symbol.replace(".", "")
        df = ak.stock_zh_index_daily(symbol=ak_symbol)
        df["date"] = pd.to_datetime(df["date"])
        df = df.set_index("date").sort_index()
        df = df[["close"]]
        start_dt = pd.to_datetime(start)
        end_dt   = pd.to_datetime(end)
        df = df.loc[start_dt:end_dt]
        df.to_pickle(cache_path)
        return df

    def get_stock_universe_df(self, exclude_star: bool = True) -> pd.DataFrame:
        """
        返回股票宇宙 DataFrame（含已退市股票，消除幸存者偏差）。

        列：code, ipoDate, outDate
        exclude_star=True 时过滤科创板（sh.688xxx）。

        优先读取本地缓存 universe_all.parquet；不存在时通过 BaoStock 拉取。
        """
        cache_path = self._cache_dir / "universe_all.parquet"
        if cache_path.exists():
            df = pd.read_parquet(cache_path)
        else:
            import baostock as bs
            bs.login()
            try:
                rs = bs.query_stock_basic()
                if rs.error_code != "0":
                    raise RuntimeError(f"BaoStock 请求失败: {rs.error_msg} (code={rs.error_code})")
                df = rs.get_data()[["code", "ipoDate", "outDate"]]
            finally:
                bs.logout()
            # 只保留沪深（过滤北交所 bj.）
            df = df[df["code"].str.startswith(("sh.", "sz."))].reset_index(drop=True)
            df.to_parquet(cache_path, index=False)

        if exclude_star:
            df = df[~df["code"].str.startswith("sh.688")].reset_index(drop=True)

        return df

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
        codes_hash = hashlib.md5(",".join(sorted(codes)).encode()).hexdigest()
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
                if rs.error_code != "0":
                    warnings.warn(
                        f"BaoStock 请求失败，跳过 {code}: {rs.error_msg} (code={rs.error_code})",
                        stacklevel=2,
                    )
                    continue
                df_code = rs.get_data()
                if df_code is not None and not df_code.empty:
                    all_rows.extend(df_code.to_dict("records"))
        finally:
            bs.logout()

        df = _parse_daily_bars(all_rows)
        # 只缓存有效数据，避免网络失败时写入空文件导致后续读取异常
        if not df.empty:
            df.to_parquet(cache_path, index=False)
        return df
