# run/factor_analysis.py
"""
因子贡献分析：逐条测试 EODSignal 11 个条件的过滤率与胜率贡献。

方法：
  1. 对每个交易日，应用"全部条件"得到最终选股池，记录 T+2 收益
  2. 逐一"去掉某个条件"，统计：
     a. 过滤率：该条件过滤掉多少股票（占通过前面所有条件的比例）
     b. 胜率变化：去掉该条件后，最终选股池胜率是否提升/下降
  3. 每个条件单独作用时（仅用这一个条件），胜率是多少
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pandas as pd
import numpy as np

sys.path.insert(0, str(Path(__file__).parent.parent))

from data.bao_fetcher import BaoFetcher


# ── 复现 EODSignal 的各个条件，但拆开返回中间结果 ────────────────────

MARKET_CAP_MIN_B = 50.0
MARKET_CAP_MAX_B = 500.0
PCTCHG_MIN = 2.0
PCTCHG_MAX = 7.0
TURN_MIN = 3.0
TURN_MAX = 12.0
VOLUME_RATIO_MIN = 1.5
AMPLITUDE_MAX = 0.07
LIMIT_UP_THRESHOLD = 9.5
RECENT_WINDOW = 20


def apply_conditions(today: pd.DataFrame, all_bars: pd.DataFrame, query_str: str,
                     skip: str | None = None) -> pd.DataFrame:
    """
    应用全部条件（可跳过某一条）。返回通过的 DataFrame。
    skip：条件名称，如 "c5_pctchg"
    """

    def s(name): return name == skip  # 是否跳过该条件

    # C2 非停牌
    if not s("c2_tradestatus"):
        today = today[today["tradestatus"] == "1"]
    if today.empty: return today

    # C3 非ST
    if not s("c3_st"):
        today = today[today["isST"] == "0"]
    if today.empty: return today

    # C6 换手率
    if not s("c6_turn"):
        today = today[(today["turn"] >= TURN_MIN) & (today["turn"] <= TURN_MAX)]
    if today.empty: return today

    # C5 涨幅
    if not s("c5_pctchg"):
        today = today[(today["pctChg"] >= PCTCHG_MIN) & (today["pctChg"] <= PCTCHG_MAX)]
    if today.empty: return today

    # C8 振幅
    if not s("c8_amplitude"):
        today = today[today["preclose"] > 0]
        today = today[(today["high"] - today["low"]) / today["preclose"] < AMPLITUDE_MAX]
    if today.empty: return today

    # C9 未涨停
    if not s("c9_no_limitup"):
        today = today[today["pctChg"] < LIMIT_UP_THRESHOLD]
    if today.empty: return today

    # C7 量比
    if not s("c7_vol_ratio"):
        hist = all_bars[all_bars["date"] < query_str]
        vol5 = (
            hist.sort_values("date")
            .groupby("code")["volume"]
            .apply(lambda s: s.tail(5).mean())
        )
        valid = []
        for _, row in today.iterrows():
            avg = vol5.get(row["code"], 0)
            if avg > 0 and row["volume"] / avg > VOLUME_RATIO_MIN:
                valid.append(row["code"])
        today = today[today["code"].isin(valid)]
    if today.empty: return today

    # C10 MA多头排列
    if not s("c10_ma"):
        hist_full = all_bars[all_bars["date"] <= query_str]
        codes = set(today["code"])
        grouped = (
            hist_full[hist_full["code"].isin(codes)]
            .sort_values("date")
            .groupby("code")["close"]
        )
        valid = []
        for code, prices in grouped:
            tail = prices.tail(25).to_numpy()
            if len(tail) < 20: continue
            if tail[-5:].mean() > tail[-10:].mean() > tail[-20:].mean():
                valid.append(code)
        today = today[today["code"].isin(valid)]
    if today.empty: return today

    # C11 近20日有涨停
    if not s("c11_recent_lim"):
        hist = all_bars[all_bars["date"] < query_str]
        codes = set(today["code"])
        grouped = (
            hist[hist["code"].isin(codes)]
            .sort_values("date")
            .groupby("code")["pctChg"]
        )
        valid = []
        for code, pcts in grouped:
            if (pcts.tail(RECENT_WINDOW) >= LIMIT_UP_THRESHOLD).any():
                valid.append(code)
        today = today[today["code"].isin(valid)]
    if today.empty: return today

    # C1 市值
    if not s("c1_mktcap"):
        today = today.copy()
        today["market_cap_b"] = today["amount"] * 100 / today["turn"] / 1e8
        today = today[
            (today["market_cap_b"] >= MARKET_CAP_MIN_B) &
            (today["market_cap_b"] <= MARKET_CAP_MAX_B)
        ]
    return today


def get_t2_return(codes: list, query_str: str, all_bars: pd.DataFrame) -> list[float]:
    """计算股票在 query_date 后第2个交易日的开盘收益（即实际买入 T+1 open → T+2 open）。"""
    future = all_bars[all_bars["date"] > query_str].sort_values("date")
    returns = []
    for code in codes:
        rows = future[future["code"] == code]
        if len(rows) < 2:
            continue
        t1_open = float(rows.iloc[0]["open"])  # T+1 开盘（买入价）
        t2_open = float(rows.iloc[1]["open"])  # T+2 开盘（卖出价）
        if t1_open > 0:
            returns.append((t2_open - t1_open) / t1_open)
    return returns


def main():
    fetcher = BaoFetcher(cache_dir="data/cache")

    # 使用已有缓存
    print("载入缓存数据...")
    universe_df = fetcher.get_stock_universe_df()
    period_mask = (
        (universe_df["ipoDate"] <= "2023-12-31") &
        ((universe_df["outDate"] == "") | (universe_df["outDate"] == "0000-00-00") |
         (universe_df["outDate"] >= "2022-01-01"))
    )
    all_codes = universe_df.loc[period_mask, "code"].tolist()[:300]  # 用同一批300只股票

    daily_bars = fetcher.get_daily_bars(all_codes, "2021-11-01", "2023-12-31")
    print(f"数据行数：{len(daily_bars):,}  股票数：{daily_bars['code'].nunique()}")

    trading_days_raw = fetcher.get_trading_calendar("2022-01-01", "2023-12-31")
    # 留出 T+2 出场所需的尾部数据
    trading_days = [d for d in trading_days_raw
                    if date(2022, 1, 1) <= d <= date(2023, 12, 1)]

    CONDITIONS = [
        "c2_tradestatus", "c3_st", "c5_pctchg", "c6_turn",
        "c7_vol_ratio", "c8_amplitude", "c9_no_limitup",
        "c10_ma", "c11_recent_lim", "c1_mktcap",
    ]
    NAMES = {
        "c1_mktcap":      "C1  市值50-500亿",
        "c2_tradestatus": "C2  非停牌",
        "c3_st":          "C3  非ST",
        "c4_weekday":     "C4  非周五（已在外层）",
        "c5_pctchg":      "C5  涨幅2-7%",
        "c6_turn":        "C6  换手率3-12%",
        "c7_vol_ratio":   "C7  量比>1.5",
        "c8_amplitude":   "C8  振幅<7%",
        "c9_no_limitup":  "C9  未涨停",
        "c10_ma":         "C10 MA多头排列",
        "c11_recent_lim": "C11 近20日有涨停",
    }

    # ── 统计收集 ──────────────────────────────────────────────────────
    stats_base = []     # baseline（全部条件）
    stats_drop = {c: [] for c in CONDITIONS}   # 去掉某条件后

    total_days = len(trading_days)
    for i, d in enumerate(trading_days):
        if d.weekday() == 4:   # 周五直接跳
            continue
        if i % 50 == 0:
            print(f"  进度 {i}/{total_days}...")

        query_str = d.strftime("%Y-%m-%d")
        day_data = daily_bars[daily_bars["date"] == query_str].copy()
        if day_data.empty:
            continue

        # baseline
        base = apply_conditions(day_data.copy(), daily_bars, query_str, skip=None)
        if not base.empty:
            rets = get_t2_return(base["code"].tolist(), query_str, daily_bars)
            stats_base.extend(rets)

        # 逐条去掉
        for cond in CONDITIONS:
            dropped = apply_conditions(day_data.copy(), daily_bars, query_str, skip=cond)
            if not dropped.empty:
                rets = get_t2_return(dropped["code"].tolist(), query_str, daily_bars)
                stats_drop[cond].extend(rets)

    # ── 输出结果 ──────────────────────────────────────────────────────
    print("\n" + "=" * 70)
    print("  因子贡献分析（2022-2023，300只股票）")
    print("=" * 70)

    base_arr = np.array(stats_base)
    base_n = len(base_arr)
    base_wr = (base_arr > 0).mean() if base_n > 0 else 0
    base_mean = base_arr.mean() if base_n > 0 else 0
    print(f"\n  基准（全部11条件）：{base_n} 笔  胜率 {base_wr:.1%}  平均收益 {base_mean:.2%}")

    print(f"\n  {'条件':<22} {'去掉后笔数':>8} {'胜率变化':>10} {'均收益变化':>12} {'此条件过滤率':>12}")
    print("  " + "-" * 66)

    rows = []
    for cond in CONDITIONS:
        arr = np.array(stats_drop[cond])
        n = len(arr)
        if n == 0:
            continue
        wr = (arr > 0).mean()
        mean_ret = arr.mean()
        wr_delta = wr - base_wr
        ret_delta = mean_ret - base_mean
        filter_rate = 1 - (base_n / n) if n > 0 else 0
        rows.append((cond, n, wr, mean_ret, wr_delta, ret_delta, filter_rate))

    # 按胜率提升降序排列（去掉该条件后胜率最高 = 该条件最有害，最应该删）
    # 按胜率下降降序排列（去掉该条件后胜率最低 = 该条件贡献最大，最重要）
    rows.sort(key=lambda x: x[4])  # wr_delta 升序 = 最重要的排前面

    for cond, n, wr, mean_ret, wr_delta, ret_delta, fr in rows:
        name = NAMES.get(cond, cond)
        sign = "+" if wr_delta >= 0 else ""
        sign2 = "+" if ret_delta >= 0 else ""
        print(f"  {name:<22} {n:>8}  {sign}{wr_delta:>+7.1%}  {sign2}{ret_delta:>+9.2%}  {fr:>10.1%}")

    print("\n  说明：")
    print("  - 去掉该条件后胜率下降（负值）→ 该条件有正贡献，很重要")
    print("  - 去掉该条件后胜率上升（正值）→ 该条件在筛选好股票，但限制了覆盖率")
    print("  - 过滤率高 + 胜率贡献小 → 过于严格，应考虑放宽")


if __name__ == "__main__":
    main()
