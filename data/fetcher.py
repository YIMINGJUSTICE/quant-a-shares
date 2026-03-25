import hashlib
import pandas as pd
from pathlib import Path
from datetime import date
from typing import List, Optional, Union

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
        if jqdatasdk is None:
            raise ImportError("jqdatasdk 未安装，请执行: pip install jqdatasdk")
        if not self._authenticated:
            jqdatasdk.auth(self._username, self._password)
            self._authenticated = True

    def _cache_path(self, key: str) -> Path:
        """根据请求参数生成缓存文件路径。"""
        h = hashlib.md5(key.encode()).hexdigest()
        return self.cache_dir / f"{h}.parquet"

    def _read_cache(self, cache_file: Path) -> Optional[pd.DataFrame]:
        if cache_file.exists():
            return pd.read_parquet(cache_file)
        return None

    def _write_cache(self, df: pd.DataFrame, cache_file: Path):
        df.to_parquet(cache_file, index=True)

    def get_daily_bars(
        self,
        codes: List[str],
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

        if not codes:
            return pd.DataFrame()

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
            df = df.copy()
            df["code"] = code
            frames.append(df)

        result = pd.concat(frames)
        result.index.name = "date"
        self._write_cache(result, cache_file)
        return result

    def get_minute_bars(
        self,
        codes: List[str],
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

        if not codes:
            return pd.DataFrame()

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
            df = df.copy()
            df["code"] = code
            frames.append(df)

        result = pd.concat(frames)
        result.index.name = "datetime"
        self._write_cache(result, cache_file)
        return result

    def get_trading_days(self, start_date: str, end_date: str) -> List[date]:
        """返回指定区间内的交易日列表。"""
        self._ensure_auth()
        return list(jqdatasdk.get_trade_days(start_date=start_date, end_date=end_date))
