"""全量历史数据下载脚本（并发版）。

下载 A 股（沪深，含退市）2010-2024 日线数据（后复权），
每支股票存为独立 parquet：data/bars/{sh_600000}.parquet。

使用：
    python run/download_history.py                  # 全量下载（5 并发）
    python run/download_history.py --workers 3      # 自定义并发数
    python run/download_history.py --test           # 仅下载前 40 支

特性：
    - 断点续传：已存在的文件自动跳过
    - 每个 worker 独立 BaoStock 连接，互不干扰
    - 单次请求 30 秒超时，不会卡死
    - 含退市股（消除幸存者偏差）
"""
from __future__ import annotations

import argparse
import socket
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import baostock as bs
import pandas as pd

START_DATE = "2010-01-01"
END_DATE = "2024-12-31"
BARS_DIR = Path("data/bars")
ADJUSTFLAG = "1"  # 后复权
FIELDS = ("date,code,open,high,low,close,preclose,"
          "volume,amount,turn,pctChg,tradestatus,isST,peTTM,pbMRQ")
FLOAT_COLS = ["open", "high", "low", "close", "preclose",
              "volume", "amount", "turn", "pctChg", "peTTM", "pbMRQ"]


def _code_to_path(code: str, bars_dir: Path) -> Path:
    return bars_dir / (code.replace(".", "_") + ".parquet")


def _parse_bars(df: pd.DataFrame) -> pd.DataFrame:
    for col in FLOAT_COLS:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)
    return df


def fetch_all_codes() -> list[str]:
    """获取全部沪深 A 股代码（含退市），type=1 过滤指数/ETF/债券。"""
    rs = bs.query_stock_basic()
    if rs.error_code != "0":
        raise RuntimeError(f"获取股票列表失败: {rs.error_msg}")
    df = rs.get_data()
    return [
        row["code"] for _, row in df.iterrows()
        if row.get("type") == "1"
        and isinstance(row["code"], str)
        and (row["code"].startswith("sh.") or row["code"].startswith("sz."))
    ]


def worker(args: tuple) -> tuple[int, int, int]:
    """单个下载进程：独立登录 BaoStock，处理分配的 codes 列表。"""
    chunk, start, end, bars_dir_str, worker_id = args
    bars_dir = Path(bars_dir_str)

    import baostock as bs  # noqa: PLC0415 — 每个子进程独立导入
    bs.login()

    ok = skip = fail = 0
    try:
        for i, code in enumerate(chunk):
            path = _code_to_path(code, bars_dir)
            if path.exists():
                skip += 1
                continue

            old_timeout = socket.getdefaulttimeout()
            socket.setdefaulttimeout(30)
            try:
                rs = bs.query_history_k_data_plus(
                    code, FIELDS,
                    start_date=start, end_date=end,
                    frequency="d", adjustflag=ADJUSTFLAG,
                )
                if rs.error_code == "0":
                    df = rs.get_data()
                    if df is not None and not df.empty:
                        _parse_bars(df).to_parquet(path, index=False)
                        ok += 1
                    else:
                        skip += 1
                else:
                    skip += 1
            except Exception:
                fail += 1
            finally:
                socket.setdefaulttimeout(old_timeout)

            if (i + 1) % 100 == 0:
                print(f"  [worker{worker_id}] {i+1}/{len(chunk)} ok={ok} skip={skip} fail={fail}",
                      flush=True)
    finally:
        bs.logout()

    return ok, skip, fail


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", default=START_DATE)
    parser.add_argument("--end", default=END_DATE)
    parser.add_argument("--workers", type=int, default=5)
    parser.add_argument("--test", action="store_true", help="仅下载前 40 支")
    args = parser.parse_args()

    BARS_DIR.mkdir(parents=True, exist_ok=True)

    print("登录 BaoStock 获取股票列表...", flush=True)
    bs.login()
    codes = fetch_all_codes()
    bs.logout()
    print(f"共 {len(codes)} 支股票", flush=True)

    if args.test:
        codes = codes[:40]

    to_download = [c for c in codes if not _code_to_path(c, BARS_DIR).exists()]
    already = len(codes) - len(to_download)
    if already:
        print(f"已有 {already} 支，跳过；需下载 {len(to_download)} 支", flush=True)

    if not to_download:
        print("全部已下载完毕。", flush=True)
        return

    # 按 worker 数量交叉分片（均匀负载）
    n = min(args.workers, len(to_download))
    chunks = [to_download[i::n] for i in range(n)]

    print(f"启动 {n} 个并发 worker...", flush=True)
    t0 = time.time()

    total_ok = total_skip = total_fail = 0
    with ProcessPoolExecutor(max_workers=n) as executor:
        futures = {
            executor.submit(worker, (chunk, args.start, args.end, str(BARS_DIR), i)): i
            for i, chunk in enumerate(chunks)
        }
        for fut in as_completed(futures):
            wid = futures[fut]
            ok, skip, fail = fut.result()
            total_ok += ok
            total_skip += skip
            total_fail += fail
            print(f"  [worker{wid}] 完成 ok={ok} skip={skip} fail={fail}", flush=True)

    elapsed = time.time() - t0
    total = len(list(BARS_DIR.glob("*.parquet")))
    print(f"\n完成：{total} 个文件，耗时 {elapsed/60:.1f} 分钟", flush=True)
    print(f"本次：成功 {total_ok}，无数据跳过 {total_skip}，超时/失败 {total_fail}", flush=True)


if __name__ == "__main__":
    main()
