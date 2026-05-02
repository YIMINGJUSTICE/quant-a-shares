"""
水上MACD金叉 快速回测（零手续费零滑点）

信号定义：
  - DIF 上穿 DEA（金叉）
  - 金叉发生时 DIF > 0（水上，即0轴以上）

对照组：
  - 普通MACD金叉（DIF 上穿 DEA，不限0轴位置）

买入：信号日 T+1 开盘（无滑点）
卖出：持有 N 个交易日后 T+1 开盘（无滑点）
成本：零（仅看信号本身的预测力）

过滤条件：
  - 非ST、非停牌
  - 涨跌幅 < ±9.5%（排除涨跌停）
  - 市值 50-500 亿
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent.parent))

from data.bao_fetcher import BaoFetcher

# ── 参数 ─────────────────────────────────────────────────────────────────────
BUFFER_START  = "2021-11-01"
OVERALL_START = "2022-01-01"
OVERALL_END   = "2024-12-31"
HOLD_DAYS_LIST = [1, 5, 10, 20, 60]

CAP_MIN_B = 50
CAP_MAX_B = 500

SPLIT_PERIODS = [
    ("2022（熊市）", "2022-01-01", "2022-12-31"),
    ("2023（震荡）", "2023-01-01", "2023-12-31"),
    ("2024（牛市）", "2024-01-01", "2024-12-31"),
]


def load_and_precompute() -> tuple[pd.DataFrame, list]:
    fetcher = BaoFetcher(cache_dir="data/cache")

    print("[数据] 交易日历...")
    trading_days = fetcher.get_trading_calendar(BUFFER_START, OVERALL_END)

    print("[数据] 股票宇宙...")
    universe_df = fetcher.get_stock_universe_df(exclude_star=True)
    ipo_ok = universe_df["ipoDate"] <= OVERALL_END
    out_ok = (
        (universe_df["outDate"] == "") |
        (universe_df["outDate"] == "0000-00-00") |
        (universe_df["outDate"] >= OVERALL_START)
    )
    codes = universe_df.loc[ipo_ok & out_ok, "code"].tolist()
    codes = [c for c in codes if not c.startswith("sz.3")]

    print(f"[数据] 拉取日线（{len(codes)} 只）...")
    bars = fetcher.get_daily_bars(codes, BUFFER_START, OVERALL_END)
    print(f"  完成，共 {len(bars):,} 行")

    print("[预计算] MACD 列...")
    bars = bars.sort_values(["code", "date"]).reset_index(drop=True)
    grp = bars.groupby("code")

    ema12 = grp["close"].transform(lambda s: s.ewm(span=12, adjust=False).mean())
    ema26 = grp["close"].transform(lambda s: s.ewm(span=26, adjust=False).mean())
    bars["_dif"] = ema12 - ema26
    bars["_dea"] = grp["_dif"].transform(lambda s: s.ewm(span=9, adjust=False).mean())
    bars["_dif_prev"] = grp["_dif"].transform(lambda s: s.shift(1))
    bars["_dea_prev"] = grp["_dea"].transform(lambda s: s.shift(1))
    bars["_cap_b"] = np.where(
        bars["turn"] > 0,
        bars["amount"] * 100 / bars["turn"] / 1e8,
        np.nan,
    )
    print("  预计算完成")
    return bars, trading_days


def build_signals(bars: pd.DataFrame, above_zero: bool) -> pd.DataFrame:
    """构建金叉信号。above_zero=True 时只取水上金叉（DIF>0）。"""
    df = bars[
        (bars["date"] >= OVERALL_START) &
        (bars["date"] <= OVERALL_END)
    ].copy()

    df = df[df["tradestatus"] == "1"]
    df = df[df["isST"] == "0"]
    df = df[(df["pctChg"] < 9.5) & (df["pctChg"] > -9.5)]
    df = df[(df["_cap_b"] >= CAP_MIN_B) & (df["_cap_b"] <= CAP_MAX_B)]
    df = df[df["_dif_prev"].notna() & df["_dea_prev"].notna()]

    # 金叉：DIF 上穿 DEA
    cross_mask = (df["_dif_prev"] <= df["_dea_prev"]) & (df["_dif"] > df["_dea"])

    if above_zero:
        cross_mask &= (df["_dif"] > 0)   # 水上：金叉时 DIF > 0

    signals = df[cross_mask][["date", "code"]].copy()
    return signals


def compute_returns(
    signals: pd.DataFrame,
    bars: pd.DataFrame,
    trading_days: list,
    hold_days: int,
) -> pd.DataFrame:
    open_idx = bars.set_index(["date", "code"])["open"]
    day_list = [d.isoformat() for d in trading_days]
    day_idx  = {d: i for i, d in enumerate(day_list)}

    records = []
    for _, row in signals.iterrows():
        idx_sig = day_idx.get(row["date"])
        if idx_sig is None:
            continue
        buy_idx  = idx_sig + 1
        sell_idx = buy_idx + hold_days
        if sell_idx >= len(day_list):
            continue
        try:
            buy_p  = float(open_idx.loc[(day_list[buy_idx],  row["code"])])
            sell_p = float(open_idx.loc[(day_list[sell_idx], row["code"])])
        except KeyError:
            continue
        if buy_p <= 0 or sell_p <= 0:
            continue
        records.append({
            "signal_date": row["date"],
            "gross_return": (sell_p - buy_p) / buy_p,
        })
    return pd.DataFrame(records)


def print_stats(trades: pd.DataFrame, label: str, start: str, end: str) -> None:
    sub = trades[(trades["signal_date"] >= start) & (trades["signal_date"] <= end)]
    if sub.empty:
        print(f"  {label}: 无交易")
        return
    n   = len(sub)
    wr  = (sub["gross_return"] > 0).mean() * 100
    avg = sub["gross_return"].mean() * 100
    p25 = sub["gross_return"].quantile(0.25) * 100
    p75 = sub["gross_return"].quantile(0.75) * 100
    print(f"  {label}: {n:,} 笔  胜率 {wr:.1f}%  均值 {avg:+.2f}%  "
          f"[P25 {p25:+.2f}% / P75 {p75:+.2f}%]")


def main() -> None:
    bars, trading_days = load_and_precompute()

    sigs_all   = build_signals(bars, above_zero=False)
    sigs_above = build_signals(bars, above_zero=True)

    print(f"\n[信号量] 普通金叉：{len(sigs_all):,} 条  |  水上金叉（DIF>0）：{len(sigs_above):,} 条")
    print(f"  水上金叉占比：{len(sigs_above)/len(sigs_all)*100:.1f}%\n")

    for hold_days in HOLD_DAYS_LIST:
        print(f"{'═'*55}")
        print(f"  持仓 {hold_days} 日（零成本，只看信号预测力）")
        print(f"{'─'*55}")

        trades_all   = compute_returns(sigs_all,   bars, trading_days, hold_days)
        trades_above = compute_returns(sigs_above, bars, trading_days, hold_days)

        print("  【普通金叉（含水下）】")
        for label, s, e in SPLIT_PERIODS:
            print_stats(trades_all, label, s, e)

        print("  【水上金叉（DIF > 0）】")
        for label, s, e in SPLIT_PERIODS:
            print_stats(trades_above, label, s, e)
        print()


if __name__ == "__main__":
    main()
