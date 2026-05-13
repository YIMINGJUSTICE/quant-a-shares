"""
data/ak_downloader.py

用 akshare 批量下载 A 股日线数据，存为 BaoFetcher 兼容的 Parquet 文件。
输出格式与 bao_fetcher.get_daily_bars() 完全一致：
  date(str), code(sh./sz. 前缀), open, high, low, close, preclose,
  volume, amount, turn, pctChg, tradestatus, isST

使用方式：
    cd ~/PycharmProjects/quant-a-shares
    venv/bin/python data/ak_downloader.py

运行时间：300-500 只股票约 3-5 分钟；3000+ 约 20-40 分钟（取决于网络）
"""
from __future__ import annotations

import hashlib
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import List

import pandas as pd
import sys

sys.path.insert(0, str(Path(__file__).parent.parent))

CACHE_DIR   = Path("data/cache")
BUFFER_START = "20211101"   # akshare 格式 YYYYMMDD
OVERALL_END  = "20241231"
BAO_START    = "2021-11-01" # bao_fetcher 格式 YYYY-MM-DD（用于文件名）
BAO_END      = "2024-12-31"

MAX_WORKERS  = 5            # 并发线程数（akshare 有限速，别超过 8）
RETRY        = 2            # 单只股票失败后重试次数


def _code_to_ak(bao_code: str) -> str:
    """sh.600000 → 600000"""
    return bao_code.split(".")[1]


def _prefix(six_digit: str) -> str:
    """根据股票代码首位判断沪深前缀"""
    return "sh" if six_digit.startswith("6") else "sz"


def _fetch_one(bao_code: str) -> pd.DataFrame | None:
    """拉取单只股票日线，返回 BaoFetcher 格式的 DataFrame（失败返回 None）。"""
    import akshare as ak

    ak_code = _code_to_ak(bao_code)
    for attempt in range(RETRY + 1):
        try:
            df = ak.stock_zh_a_hist(
                symbol=ak_code,
                period="daily",
                start_date=BUFFER_START,
                end_date=OVERALL_END,
                adjust="",          # 不复权，与 baostock adjustflag="3" 一致
            )
            if df is None or df.empty:
                return None

            # 列名映射
            df = df.rename(columns={
                "日期":   "date",
                "开盘":   "open",
                "收盘":   "close",
                "最高":   "high",
                "最低":   "low",
                "成交量": "volume",   # akshare 单位：手（100股）→ 换算后与 baostock 保持一致
                "成交额": "amount",   # 元
                "涨跌幅": "pctChg",
                "换手率": "turn",
            })

            # baostock volume 单位是"股"，akshare 是"手"（1手=100股）
            df["volume"] = df["volume"] * 100

            # preclose：close / (1 + pctChg/100)；pctChg=0 时用 close
            safe_pct = df["pctChg"].replace(0, float("nan"))
            df["preclose"] = (df["close"] / (1 + safe_pct / 100)).fillna(df["close"])

            df["date"]        = df["date"].astype(str)      # YYYY-MM-DD str
            df["code"]        = bao_code                    # sh.600000
            df["tradestatus"] = (df["volume"] > 0).astype(int).astype(str)
            df["isST"]        = "0"                         # akshare 无每日 ST 标记

            cols = ["date", "code", "open", "high", "low", "close", "preclose",
                    "volume", "amount", "turn", "pctChg", "tradestatus", "isST"]
            return df[cols]

        except Exception as e:
            if attempt < RETRY:
                time.sleep(1)
            else:
                return None

    return None


def download_all(codes: List[str]) -> pd.DataFrame:
    """并发下载所有股票，返回合并后的 DataFrame。"""
    results = []
    failed  = []
    total   = len(codes)
    done    = 0

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        future_to_code = {executor.submit(_fetch_one, c): c for c in codes}
        for future in as_completed(future_to_code):
            code = future_to_code[future]
            done += 1
            try:
                df = future.result()
                if df is not None and not df.empty:
                    results.append(df)
                else:
                    failed.append(code)
            except Exception:
                failed.append(code)

            if done % 100 == 0 or done == total:
                print(f"  进度：{done}/{total}  已获取：{len(results)}  失败：{len(failed)}")

    if failed:
        print(f"[警告] {len(failed)} 只股票获取失败，略过：{failed[:5]}{'...' if len(failed)>5 else ''}")

    if not results:
        return pd.DataFrame()
    return pd.concat(results, ignore_index=True)


def main() -> None:
    # 1. 读取股票宇宙
    universe_path = CACHE_DIR / "universe_all.parquet"
    if not universe_path.exists():
        print("[错误] 找不到 universe_all.parquet，请先运行 BaoFetcher 构建宇宙文件")
        return

    universe_df = pd.read_parquet(universe_path)
    OVERALL_START_STR = "2022-01-01"
    OVERALL_END_STR   = BAO_END

    ipo_ok = universe_df["ipoDate"] <= OVERALL_END_STR
    out_ok = (
        universe_df["outDate"].isin(["", "0000-00-00"]) |
        (universe_df["outDate"] >= OVERALL_START_STR)
    )
    all_codes = universe_df.loc[ipo_ok & out_ok, "code"].tolist()
    all_codes = [c for c in all_codes if not c.startswith(("sz.3", "sh.688"))]
    print(f"[宇宙] 沪深主板：{len(all_codes)} 只股票")

    # 2. 计算目标缓存文件名
    codes_hash = hashlib.md5(",".join(sorted(all_codes)).encode()).hexdigest()
    cache_path = CACHE_DIR / f"bao_{BAO_START}_{BAO_END}_{codes_hash}.parquet"
    print(f"[缓存] 目标文件：{cache_path.name}")

    if cache_path.exists():
        existing = pd.read_parquet(cache_path)
        if len(existing) > 1000:
            print(f"[跳过] 缓存已存在且有效（{len(existing):,} 行），无需重新下载")
            return
        else:
            print(f"[警告] 缓存存在但数据异常（{len(existing)} 行），将重新下载")
            cache_path.unlink()

    # 3. 下载
    print(f"\n[下载] 开始，{MAX_WORKERS} 线程并发...")
    t0 = time.time()
    df = download_all(all_codes)

    if df.empty:
        print("[错误] 未获取到任何数据，中止")
        return

    elapsed = time.time() - t0
    print(f"\n[完成] {len(df):,} 行，耗时 {elapsed:.1f}s（{elapsed/60:.1f} 分钟）")

    # 4. 保存
    df.to_parquet(cache_path, index=False)
    print(f"[保存] → {cache_path}")


if __name__ == "__main__":
    main()
