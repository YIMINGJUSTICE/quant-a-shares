# run/grid_search.py
"""
入场 / 出场条件网格搜索。

方法：
  1. 对每个交易日（非周五 + M2 非 PAUSED），应用除 pctChg 以外的全部过滤条件
  2. 收集候选股及其 pctChg 值
  3. 计算多个出场时间点的净收益（扣万五手续费）：
       T+1 收盘 / T+2 开盘（当前默认）/ T+3~T+6 开盘
  4. 输出两张矩阵：
       A. pctChg 1% 区间 × 出场时间 —— 胜率 + 均收益
       B. pctChg 下限阈值（>=X%）× 出场时间 —— 同上
  5. 列出 Top 10 最优组合（按胜率 / 均收益分别排名）

用法：
    python run/grid_search.py                   # 全三年（2022-2024）
    python run/grid_search.py --year 2023       # 只看某一年
    python run/grid_search.py --max-stocks 300  # 快速验证
"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent.parent))

from data.bao_fetcher import BaoFetcher
from market.regime import MarketRegimeFilter

# ── 交易成本 ──────────────────────────────────────────────────────────
BUY_COST  = 0.0005   # 万五佣金
SELL_COST = 0.0015   # 万五佣金 + 印花税

# ── EODSignal 其他条件参数（与 eod_signal.py 一致）───────────────────
TURN_MIN          = 3.0
TURN_MAX          = 12.0
AMPLITUDE_MAX     = 0.07
LIMIT_UP_THRESHOLD = 9.5
VOLUME_RATIO_MIN  = 1.5
MARKET_CAP_MIN_B  = 50.0
MARKET_CAP_MAX_B  = 500.0

# ── 分析配置 ─────────────────────────────────────────────────────────
# 入场涨幅 1% 区间
ENTRY_BANDS = [(lo, lo + 1.0) for lo in range(1, 10)]          # (1,2),(2,3),...,(9,10)
# 入场涨幅累计阈值（>= X%）
ENTRY_FLOORS = list(range(1, 10))                              # 1,2,...,9
# 出场时间点
EXIT_COLS = ["t1_close", "t2_open", "t3_open", "t4_open", "t5_open", "t6_open"]
EXIT_LABELS = {
    "t1_close": "T+1收盘",
    "t2_open":  "T+2开盘★",   # ★ 为当前默认出场
    "t3_open":  "T+3开盘",
    "t4_open":  "T+4开盘",
    "t5_open":  "T+5开盘",
    "t6_open":  "T+6开盘",
}

MIN_SAMPLES = 15   # 少于此笔数的格子显示 "--"


# ── 核心过滤函数（除 pctChg 外的所有条件）──────────────────────────────

def apply_conditions_no_pctchg(
    today: pd.DataFrame,
    all_bars: pd.DataFrame,
    query_str: str,
) -> pd.DataFrame:
    """应用 C2/C3/C6/C8/C9/C7/C10/C1，不过滤 pctChg（调用方负责）。"""
    # C2 非停牌
    today = today[today["tradestatus"] == "1"]
    if today.empty: return today
    # C3 非ST
    today = today[today["isST"] == "0"]
    if today.empty: return today
    # C6 换手率
    today = today[(today["turn"] >= TURN_MIN) & (today["turn"] <= TURN_MAX)]
    if today.empty: return today
    # C8 振幅
    today = today[today["preclose"] > 0]
    today = today[(today["high"] - today["low"]) / today["preclose"] < AMPLITUDE_MAX]
    if today.empty: return today
    # C9 未涨停
    today = today[today["pctChg"] < LIMIT_UP_THRESHOLD]
    # 只要有正涨幅（测试范围 1%-9.5%）
    today = today[today["pctChg"] >= 1.0]
    if today.empty: return today

    # C7 量比（>1.5）
    hist = all_bars[all_bars["date"] < query_str]
    vol5 = (
        hist.sort_values("date")
        .groupby("code")["volume"]
        .apply(lambda s: s.tail(5).mean())
    )
    valid_vr = [
        row["code"] for _, row in today.iterrows()
        if vol5.get(row["code"], 0) > 0
        and row["volume"] / vol5[row["code"]] > VOLUME_RATIO_MIN
    ]
    today = today[today["code"].isin(valid_vr)]
    if today.empty: return today

    # C10 MA 多头排列
    hist_full = all_bars[all_bars["date"] <= query_str]
    codes = set(today["code"])
    ma_valid = []
    for code, prices in (
        hist_full[hist_full["code"].isin(codes)]
        .sort_values("date")
        .groupby("code")["close"]
    ):
        tail = prices.tail(25).to_numpy()
        if len(tail) >= 20 and tail[-5:].mean() > tail[-10:].mean() > tail[-20:].mean():
            ma_valid.append(code)
    today = today[today["code"].isin(ma_valid)]
    if today.empty: return today

    # C1 市值
    today = today.copy()
    today["market_cap_b"] = today["amount"] * 100 / today["turn"] / 1e8
    today = today[
        (today["market_cap_b"] >= MARKET_CAP_MIN_B) &
        (today["market_cap_b"] <= MARKET_CAP_MAX_B)
    ]
    return today


def compute_exit_returns(code: str, query_str: str, all_bars: pd.DataFrame) -> dict | None:
    """
    计算多个出场时间点的净收益（T+1 开盘为买入价）。
    需要 T+1~T+6 共 6 行数据；数据不足则返回 None。
    """
    future = all_bars[all_bars["date"] > query_str].sort_values("date")
    rows = future[future["code"] == code]
    if len(rows) < 6:
        return None

    t1_open = float(rows.iloc[0]["open"])
    if t1_open <= 0:
        return None

    cost = BUY_COST + SELL_COST
    return {
        "t1_close": (float(rows.iloc[0]["close"]) - t1_open) / t1_open - cost,
        "t2_open":  (float(rows.iloc[1]["open"])  - t1_open) / t1_open - cost,
        "t3_open":  (float(rows.iloc[2]["open"])  - t1_open) / t1_open - cost,
        "t4_open":  (float(rows.iloc[3]["open"])  - t1_open) / t1_open - cost,
        "t5_open":  (float(rows.iloc[4]["open"])  - t1_open) / t1_open - cost,
        "t6_open":  (float(rows.iloc[5]["open"])  - t1_open) / t1_open - cost,
    }


# ── 输出辅助 ──────────────────────────────────────────────────────────

def _cell(arr: pd.Series, col: str) -> str:
    """格式化一个矩阵格子：胜率(均收益)，数据不足返回 '--'。"""
    data = arr.dropna()
    if len(data) < MIN_SAMPLES:
        return "     --    "
    wr = (data > 0).mean()
    mr = data.mean()
    return f" {wr:4.0%}({mr:+5.2%})"


def print_matrix(df: pd.DataFrame, groups: list, group_label_fn, title: str) -> list:
    """打印一张矩阵，返回 band_results 列表供后续 Top10 排序。"""
    col_header = f"{'入场条件':<14}" + "".join(f"  {EXIT_LABELS[c]:>12}" for c in EXIT_COLS)
    print(f"\n{title}")
    print("=" * len(col_header))
    print(col_header)
    print("-" * len(col_header))

    band_results = []
    for grp in groups:
        subset, label, n = group_label_fn(df, grp)
        row_str = f"  {label:<12}  "
        for col in EXIT_COLS:
            row_str += _cell(subset[col], col) + "  "
        print(row_str + f"(n={n})")

        for col in EXIT_COLS:
            data = subset[col].dropna()
            if len(data) >= MIN_SAMPLES:
                band_results.append({
                    "entry": label,
                    "exit":  EXIT_LABELS[col],
                    "n":     len(data),
                    "win_rate": (data > 0).mean(),
                    "mean_ret": data.mean(),
                })
    return band_results


def print_top10(band_results: list, sort_key: str, title: str) -> None:
    rows = sorted(band_results, key=lambda x: x[sort_key], reverse=True)[:10]
    print(f"\n  {title}")
    print(f"  {'入场':>10}  {'出场':>10}  {'笔数':>5}  {'胜率':>7}  {'均收益':>8}")
    for r in rows:
        print(f"  {r['entry']:>10}  {r['exit']:>10}  {r['n']:>5}  "
              f"{r['win_rate']:>6.1%}  {r['mean_ret']:>+7.2%}")


# ── 主流程 ────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--year",       type=int, default=None, help="只分析某一年，如 2023")
    parser.add_argument("--max-stocks", type=int, default=300,  help="股票数量上限（默认300）")
    args = parser.parse_args()

    fetcher = BaoFetcher(cache_dir="data/cache")

    # ── 加载数据 ──────────────────────────────────────────────────────
    print("载入数据...")
    universe_df = fetcher.get_stock_universe_df()
    period_mask = (
        (universe_df["ipoDate"] <= "2024-12-31") &
        (
            (universe_df["outDate"] == "") |
            (universe_df["outDate"] == "0000-00-00") |
            (universe_df["outDate"] >= "2022-01-01")
        )
    )
    all_codes = universe_df.loc[period_mask, "code"].tolist()[: args.max_stocks]
    daily_bars = fetcher.get_daily_bars(all_codes, "2021-11-01", "2024-12-31")
    print(f"  {len(daily_bars):,} 行  {daily_bars['code'].nunique()} 只股票")

    # M2
    csi300 = fetcher.get_index_bars("sh.000300", "2021-05-01", "2024-12-31")
    regime_dict = {ts.date(): s for ts, s in MarketRegimeFilter().compute(csi300).items()}

    # 交易日
    yr_start = f"{args.year}-01-01" if args.year else "2022-01-01"
    yr_end   = f"{args.year}-12-31" if args.year else "2024-12-31"
    raw_days = fetcher.get_trading_calendar("2022-01-01", "2024-12-31")
    trading_days = [
        d for d in raw_days
        if date.fromisoformat(yr_start) <= d <= date.fromisoformat(yr_end)
    ]

    # ── 收集信号 ──────────────────────────────────────────────────────
    scope = f"{yr_start}~{yr_end}" if not args.year else str(args.year)
    print(f"\n收集候选信号（{scope}，约需 1-3 分钟）...")
    records = []
    total = len(trading_days)

    for i, d in enumerate(trading_days):
        if d.weekday() == 4:                               # 周五
            continue
        if regime_dict.get(d, "NORMAL") == "PAUSED":      # M2 PAUSED
            continue
        if i % 100 == 0:
            print(f"  进度 {i}/{total}，已收集 {len(records)} 笔...")

        query_str = d.strftime("%Y-%m-%d")
        day_data = daily_bars[daily_bars["date"] == query_str].copy()
        if day_data.empty:
            continue

        candidates = apply_conditions_no_pctchg(day_data, daily_bars, query_str)
        if candidates.empty:
            continue

        for _, row in candidates.iterrows():
            exits = compute_exit_returns(row["code"], query_str, daily_bars)
            if exits is None:
                continue
            exits["pctChg"] = float(row["pctChg"])
            exits["date"]   = d
            exits["code"]   = row["code"]
            records.append(exits)

    if not records:
        print("无信号数据，退出。")
        return

    df = pd.DataFrame(records)
    print(f"\n总候选信号：{len(df)} 笔（涨幅 1%-9.5%，M2 非 PAUSED 期）\n")

    # ── A. 1% 区间矩阵 ────────────────────────────────────────────────
    def band_group(df, grp):
        lo, hi = grp
        sub = df[(df["pctChg"] >= lo) & (df["pctChg"] < hi)]
        label = f"{lo:.0f}~{hi:.0f}%"
        return sub, label, len(sub)

    band_results = print_matrix(
        df, ENTRY_BANDS, band_group,
        "【矩阵 A】入场涨幅 1% 区间  ×  出场时间   格子 = 胜率(均收益，扣万五)"
    )

    # ── B. 累计阈值矩阵 ───────────────────────────────────────────────
    def floor_group(df, floor):
        sub = df[df["pctChg"] >= floor]
        label = f">={floor:.0f}%"
        return sub, label, len(sub)

    floor_results = print_matrix(
        df, ENTRY_FLOORS, floor_group,
        "【矩阵 B】入场涨幅下限（>=X%）×  出场时间   格子 = 胜率(均收益，扣万五)"
    )

    all_results = band_results + floor_results

    # ── Top 10 ────────────────────────────────────────────────────────
    print("\n" + "=" * 70)
    print_top10(all_results, "win_rate", "Top 10 最高胜率组合")
    print_top10(all_results, "mean_ret", "Top 10 最高均收益组合")

    # ── 各出场时间汇总（跨所有入场条件）────────────────────────────────
    print(f"\n  {'出场时间':<12}  {'笔数':>5}  {'胜率':>7}  {'均收益':>8}  {'中位收益':>9}")
    print("  " + "-" * 50)
    for col in EXIT_COLS:
        data = df[col].dropna()
        print(f"  {EXIT_LABELS[col]:<12}  {len(data):>5}  "
              f"{(data>0).mean():>6.1%}  {data.mean():>+7.2%}  {data.median():>+8.2%}")


if __name__ == "__main__":
    main()
