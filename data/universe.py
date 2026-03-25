import json
from datetime import date
from pathlib import Path
from typing import List, Union

try:
    import jqdatasdk
except ImportError:
    jqdatasdk = None


class UniverseManager:
    """
    历史成分股快照管理器。
    - 按日期查询沪深300+中证500的历史成分股（非当前）
    - 本地JSON缓存，按日期存储，避免重复请求
    """

    def __init__(
        self,
        cache_dir: Union[str, Path],
        index_symbols: List[str],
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
        if jqdatasdk is None:
            raise ImportError("jqdatasdk 未安装，请执行: pip install jqdatasdk")
        if not self._authenticated and self._username:
            jqdatasdk.auth(self._username, self._password)
            self._authenticated = True

    def _cache_path(self, query_date: date) -> Path:
        return self.cache_dir / f"{query_date.isoformat()}.json"

    def get_stocks(self, query_date: date) -> List[str]:
        """
        返回指定日期的成分股列表（去重后的并集）。

        Args:
            query_date: 查询日期（使用当时的历史快照，避免幸存者偏差）

        Returns:
            股票代码列表，如 ["000001.XSHE", "600000.XSHG"]，已排序
        """
        cache_file = self._cache_path(query_date)
        if cache_file.exists():
            with open(cache_file) as f:
                return json.load(f)

        self._ensure_auth()
        all_stocks: set = set()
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
