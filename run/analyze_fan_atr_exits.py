"""粉丝 ATR 策略：今日尾盘买入 → 不同卖点的胜率对照。

入场基准：T 日收盘
卖点候选：
  - T+1 open（粉丝默认）
  - T+1 close, T+2 close, ..., T+N close
输出：每个卖点的均值、胜率、样本量。
"""
from __future__ import annotations

import numpy as np
from datetime import date

from run.strategy_registry import get_strategy
from run.run_strategy import _load_data, _build_signal_fn

TARGET_YEARS = {"2022", "2023", "2024"}
MAX_HOLD = 10  # 探索 T+1 ~ T+10


def main() -> None:
    cfg = get_strategy("fan_atr")
    print(f"[策略] {cfg.strategy_name}")
    print(f"[入场] today_close（粉丝默认）")
    print(f"[探索] T+1 open + T+1~T+{MAX_HOLD} close")
    print()

    trading_days, universe_df, daily_bars, bars_by_date, regime_dict, _ = _load_data(cfg, None)
    signal_fn = _build_signal_fn(cfg, daily_bars, universe_df, regime_dict, bars_by_date)
    day_index = {d: i for i, d in enumerate(trading_days)}

    # records[year][exit_key] = list of returns (%)
    records: dict = {yr: {"t1_open": []} for yr in TARGET_YEARS}
    for yr in TARGET_YEARS:
        for d in range(1, MAX_HOLD + 1):
            records[yr][f"t{d}_close"] = []
    n_sig = 0

    for day in trading_days:
        yr = str(day.year)
        if yr not in TARGET_YEARS:
            continue
        idx = day_index[day]
        if idx + MAX_HOLD + 1 >= len(trading_days):
            continue

        sigs = signal_fn(day)
        if not sigs:
            continue

        # 入场基准：T 日收盘
        today_df = bars_by_date.get(day.strftime("%Y-%m-%d"))
        if today_df is None:
            continue

        for sig in sigs:
            code = sig.code
            if code not in today_df.index:
                continue
            try:
                entry_price = float(today_df.loc[code, "close"])
                if entry_price <= 0:
                    continue
            except (TypeError, KeyError, ValueError):
                continue

            n_sig += 1

            # T+1 open（粉丝默认）
            t1 = trading_days[idx + 1]
            t1_df = bars_by_date.get(t1.strftime("%Y-%m-%d"))
            if t1_df is not None and code in t1_df.index:
                try:
                    r = (float(t1_df.loc[code, "open"]) / entry_price - 1) * 100
                    records[yr]["t1_open"].append(r)
                except (TypeError, KeyError, ValueError):
                    pass

            # T+d close
            for d in range(1, MAX_HOLD + 1):
                future = trading_days[idx + d]
                fdf = bars_by_date.get(future.strftime("%Y-%m-%d"))
                if fdf is None or code not in fdf.index:
                    continue
                try:
                    r = (float(fdf.loc[code, "close"]) / entry_price - 1) * 100
                    records[yr][f"t{d}_close"].append(r)
                except (TypeError, KeyError, ValueError):
                    pass

    # 汇总
    print(f"=" * 70)
    print(f"  总信号数：{n_sig}")
    print(f"=" * 70)

    # 按年×卖点 输出表格
    exit_keys = ["t1_open"] + [f"t{d}_close" for d in range(1, MAX_HOLD + 1)]
    exit_labels = ["T+1 开盘"] + [f"T+{d} 收盘" for d in range(1, MAX_HOLD + 1)]

    print(f"\n{'卖点':<12}", end="")
    for yr in sorted(TARGET_YEARS):
        print(f"{yr+'均值':<10} {yr+'胜率':<10}", end="")
    print(f"{'整体均值':<10} {'整体胜率':<10} {'样本数':<8}")
    print("-" * 96)

    for key, label in zip(exit_keys, exit_labels):
        all_rets = []
        line = f"{label:<12}"
        for yr in sorted(TARGET_YEARS):
            rets = records[yr][key]
            all_rets.extend(rets)
            if rets:
                m = np.mean(rets)
                wr = (np.array(rets) > 0).mean() * 100
                line += f"{m:+.2f}%    {wr:.1f}%     "
            else:
                line += f"{'—':<10}{'—':<10}"
        if all_rets:
            m = np.mean(all_rets)
            wr = (np.array(all_rets) > 0).mean() * 100
            line += f"{m:+.2f}%    {wr:.1f}%     {len(all_rets):<8}"
        print(line)

    print()
    print("=" * 70)

    # 找最优卖点（按整体均值）
    best_key = None
    best_mean = -np.inf
    summary = {}
    for key in exit_keys:
        all_rets = []
        for yr in TARGET_YEARS:
            all_rets.extend(records[yr][key])
        if all_rets:
            m = np.mean(all_rets)
            wr = (np.array(all_rets) > 0).mean() * 100
            summary[key] = (m, wr, len(all_rets))
            if m > best_mean:
                best_mean = m
                best_key = key

    if best_key:
        m, wr, n = summary[best_key]
        print(f"\n🏆 最优卖点（按均值）：{best_key}")
        print(f"   均值 {m:+.2f}% · 胜率 {wr:.1f}% · 样本 {n}")
        t1_open_m, t1_open_wr, _ = summary["t1_open"]
        print(f"\n粉丝默认（T+1 开盘）：均值 {t1_open_m:+.2f}% · 胜率 {t1_open_wr:.1f}%")


if __name__ == "__main__":
    main()
