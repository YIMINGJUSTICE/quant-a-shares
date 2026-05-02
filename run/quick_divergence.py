"""
MACD 底背驰 快速回测

信号定义：
  - 今日收盘价 = 近 20 日新低（当日 close <= 前19日 close 最低）
  - 但今日 DIF >= 近 20 日 DIF 最低（MACD 动量未创新低）
  → 价格背驰：价格新低，MACD 不新低

买入：信号日 T+1 开盘（滑点 0.1%）
卖出：持有 N 个交易日后 T+1 开盘（滑点 0.1%）
成本：万5佣金（双边）+ 印花税（卖出，2023-08-28 前千1，之后千0.5）

过滤条件（同其他策略）：
  - 非ST、非停牌
  - 涨跌幅 < ±9.5%（排除涨跌停，T+1 买不到）
  - 市值 50-500 亿
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent.parent))

from data.bao_fetcher import BaoFetcher

# ── 参数 ────────────────────────────────────────────────────────────────────
BUFFER_START   = "2021-11-01"
OVERALL_START  = "2022-01-01"
OVERALL_END    = "2024-12-31"
HOLD_DAYS_LIST = [3, 5, 10]   # 多个持仓天数对比

COMMISSION  = 0.0005   # 万5 双边
SLIPPAGE    = 0.001    # 0.1% 单边
STAMP_CUT   = date(2023, 8, 28)

LOOKBACK    = 20   # 背驰判断窗口

CAP_MIN_B   = 50
CAP_MAX_B   = 500

SPLIT_PERIODS = [
    ("2022（熊市）",  "2022-01-01", "2022-12-31"),
    ("2023（震荡）",  "2023-01-01", "2023-12-31"),
    ("2024（牛市）",  "2024-01-01", "2024-12-31"),
]


def load_data() -> tuple[pd.DataFrame, list[date]]:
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
    codes = [c for c in codes if not c.startswith("sz.3")]  # 排除创业板

    print(f"[数据] 拉取日线（{len(codes)} 只）...")
    bars = fetcher.get_daily_bars(codes, BUFFER_START, OVERALL_END)
    print(f"  完成，共 {len(bars):,} 行")
    return bars, trading_days


def precompute(bars: pd.DataFrame) -> pd.DataFrame:
    print("[预计算] MACD + 背驰列...")
    bars = bars.sort_values(["code", "date"]).reset_index(drop=True)
    grp = bars.groupby("code")

    # MACD DIF
    ema12 = grp["close"].transform(lambda s: s.ewm(span=12, adjust=False).mean())
    ema26 = grp["close"].transform(lambda s: s.ewm(span=26, adjust=False).mean())
    bars["_dif"] = ema12 - ema26

    # 滚动窗口（前 LOOKBACK 日，不含当日）
    bars["_close_min20"] = grp["close"].transform(
        lambda s: s.shift(1).rolling(LOOKBACK, min_periods=LOOKBACK).min()
    )
    bars["_dif_min20"] = grp["_dif"].transform(
        lambda s: s.shift(1).rolling(LOOKBACK, min_periods=LOOKBACK).min()
    )

    # 市值
    bars["_cap_b"] = np.where(
        bars["turn"] > 0,
        bars["amount"] * 100 / bars["turn"] / 1e8,
        np.nan,
    )
    print("  预计算完成")
    return bars


def build_signal_df(bars: pd.DataFrame) -> pd.DataFrame:
    """返回满足底背驰条件的 (date, code, open_next) 行。"""
    df = bars[
        (bars["date"] >= OVERALL_START) &
        (bars["date"] <= OVERALL_END)
    ].copy()

    # 基础过滤
    df = df[df["tradestatus"] == "1"]
    df = df[df["isST"] == "0"]
    df = df[(df["pctChg"] < 9.5) & (df["pctChg"] > -9.5)]
    df = df[(df["_cap_b"] >= CAP_MIN_B) & (df["_cap_b"] <= CAP_MAX_B)]

    # 背驰信号
    mask = (
        df["_close_min20"].notna() &
        df["_dif_min20"].notna() &
        (df["close"] <= df["_close_min20"]) &   # 价格创新低
        (df["_dif"] > df["_dif_min20"])          # MACD DIF 未创新低
    )
    signals = df[mask][["date", "code"]].copy()
    print(f"[信号] 共 {len(signals):,} 条背驰信号")
    return signals


def compute_trade_returns(
    signals: pd.DataFrame,
    bars: pd.DataFrame,
    trading_days: list[date],
    hold_days: int,
) -> pd.DataFrame:
    """为每条信号计算净收益率。"""
    # T+1 开盘价索引
    open_by_date_code = bars.set_index(["date", "code"])["open"]

    day_list = [d.isoformat() for d in trading_days]
    day_idx  = {d: i for i, d in enumerate(day_list)}

    records = []
    for _, row in signals.iterrows():
        sig_date = row["date"]
        code     = row["code"]

        idx_sig = day_idx.get(sig_date)
        if idx_sig is None:
            continue

        # 买入：T+1 开盘
        buy_idx = idx_sig + 1
        if buy_idx >= len(day_list):
            continue
        buy_date = day_list[buy_idx]

        # 卖出：T+1+hold_days 开盘
        sell_idx = buy_idx + hold_days
        if sell_idx >= len(day_list):
            continue
        sell_date = day_list[sell_idx]

        try:
            buy_open  = float(open_by_date_code.loc[(buy_date,  code)])
            sell_open = float(open_by_date_code.loc[(sell_date, code)])
        except KeyError:
            continue
        if buy_open <= 0 or sell_open <= 0:
            continue

        buy_price  = buy_open  * (1 + SLIPPAGE)
        sell_price = sell_open * (1 - SLIPPAGE)

        # 印花税（卖出方向）
        sig_date_obj = date.fromisoformat(sig_date)
        stamp = 0.001 if sig_date_obj < STAMP_CUT else 0.0005

        gross = (sell_price - buy_price) / buy_price
        cost  = COMMISSION * 2 + stamp + SLIPPAGE * 2
        net   = gross - cost

        records.append({
            "signal_date": sig_date,
            "code":        code,
            "buy_date":    buy_date,
            "sell_date":   sell_date,
            "net_return":  net,
        })

    return pd.DataFrame(records)


def annual_stats(trades: pd.DataFrame, label: str, start: str, end: str) -> None:
    subset = trades[
        (trades["signal_date"] >= start) &
        (trades["signal_date"] <= end)
    ]
    if subset.empty:
        print(f"  {label}: 无交易")
        return

    n    = len(subset)
    wins = (subset["net_return"] > 0).sum()
    wr   = wins / n * 100
    avg  = subset["net_return"].mean() * 100
    p25  = subset["net_return"].quantile(0.25) * 100
    p75  = subset["net_return"].quantile(0.75) * 100

    print(f"  {label}: {n:,} 笔  胜率 {wr:.1f}%  "
          f"均值 {avg:+.2f}%  [P25 {p25:+.2f}% / P75 {p75:+.2f}%]")


def main() -> None:
    bars, trading_days = load_data()
    bars = precompute(bars)
    signals = build_signal_df(bars)

    print()
    for hold_days in HOLD_DAYS_LIST:
        print(f"══ 持仓 {hold_days} 日 ════════════════════════════")
        trades = compute_trade_returns(signals, bars, trading_days, hold_days)
        if trades.empty:
            print("  无有效交易")
            continue
        for label, start, end in SPLIT_PERIODS:
            annual_stats(trades, label, start, end)
        print()


if __name__ == "__main__":
    main()
