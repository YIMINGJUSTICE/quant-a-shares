"""拉取节假日效应分析所需的历史数据并缓存到本地（使用 akshare）。"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import pandas as pd
import akshare as ak

CACHE_DIR = Path("data/cache")
CACHE_DIR.mkdir(parents=True, exist_ok=True)

START = "20100101"
END   = "20241231"


def fetch_index(symbol: str, name: str, cache_name: str) -> pd.Series:
    cache_path = CACHE_DIR / cache_name
    if cache_path.exists():
        df = pd.read_pickle(cache_path)
        print(f"  {name}：读取缓存 {cache_path.name}，{len(df)} 行")
        return df["close"]

    print(f"  {name}：从 akshare 拉取...")
    df = ak.stock_zh_index_daily(symbol=symbol)
    df = df.rename(columns={"date": "date", "close": "close"})
    df["date"] = pd.to_datetime(df["date"])
    df = df.set_index("date").sort_index()
    df = df[["close"]]
    # 过滤到需要的时间范围
    df = df.loc[START[:4]+"-"+START[4:6]+"-"+START[6:] : END[:4]+"-"+END[4:6]+"-"+END[6:]]
    df.to_pickle(cache_path)
    print(f"  {name}：完成，{len(df)} 行，已缓存到 {cache_path.name}")
    return df["close"]


def fetch_calendar(closes: pd.Series, cache_name: str) -> list:
    cache_path = CACHE_DIR / cache_name
    if cache_path.exists():
        import json
        days = json.loads(cache_path.read_text())
        print(f"  交易日历：读取缓存 {cache_path.name}，{len(days)} 天")
        return days

    import json
    days = [d.date().isoformat() for d in closes.index]
    cache_path.write_text(json.dumps(days))
    print(f"  交易日历：{len(days)} 个交易日，已缓存到 {cache_path.name}")
    return days


print("=" * 50)
print("拉取沪深300 (sh000300)...")
csi300 = fetch_index("sh000300", "沪深300", "index_sh_000300_2010-01-01_2024-12-31.pkl")

print("拉取上证综指 (sh000001)...")
sh001  = fetch_index("sh000001", "上证综指", "index_sh_000001_2010-01-01_2024-12-31.pkl")

print("生成交易日历...")
fetch_calendar(csi300, "calendar_2010-01-01_2024-12-31.json")

print("=" * 50)
print("全部完成！可以运行 python run/ep08_holiday_effect.py")
