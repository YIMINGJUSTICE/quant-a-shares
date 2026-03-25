from datetime import date, timedelta
from pathlib import Path
from typing import List, Union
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
        index_symbols: List[str],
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
        lookback_days: int = 20,
    ) -> pd.DataFrame:
        """
        返回指定日期可买入的股票日线数据。

        流程：
        1. 获取当日成分股列表
        2. 拉取近lookback_days日日线数据（用于计算均成交额）
        3. 标记停牌/ST/涨跌停
        4. 过滤不可交易标的和低流动性标的（用均成交额而非单日）

        Returns:
            过滤后的日线DataFrame（只保留query_date当日行）
        """
        date_str = query_date.isoformat()
        # 乘2以粗略覆盖节假日，确保获取足够的交易日数据
        start_str = (query_date - timedelta(days=lookback_days * 2)).isoformat()
        codes = self.universe.get_stocks(query_date)

        # 拉取历史数据用于计算均成交额
        bars = self.fetcher.get_daily_bars(
            codes=codes,
            start_date=start_str,
            end_date=date_str,
        )

        # 计算每只股票的近期日均成交额
        avg_turnover = (
            bars.groupby("code")["money"]
            .mean()
            .rename("avg_turnover")
            .reset_index()  # 转为含 code 和 avg_turnover 两列的 DataFrame
        )

        # 只保留query_date当日数据
        today_bars = bars[bars.index == pd.Timestamp(query_date)].copy()

        today_bars = self.preprocessor.mark_suspended(today_bars)
        today_bars = self.preprocessor.mark_limit_flags(today_bars)
        if "is_st" not in today_bars.columns:
            today_bars["is_st"] = False

        today_bars = self.preprocessor.filter_tradeable(today_bars)

        # 过滤低流动性：使用近期日均成交额，避免冷门股偶发大量
        today_bars = today_bars.merge(avg_turnover, on="code", how="left")
        today_bars = today_bars[today_bars["avg_turnover"] >= min_daily_turnover]
        today_bars = today_bars.drop(columns=["avg_turnover"])

        return today_bars
