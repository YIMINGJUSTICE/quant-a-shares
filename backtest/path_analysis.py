# backtest/path_analysis.py
"""买入后路径分析模块。

对每笔交易向前追踪 N 个交易日的 high/low，计算：
  - 最大上涨空间 (max_up)
  - 最大下跌空间 (max_dd)
  - 是否先下跌再反弹 (dd_first)

对外暴露两个函数：
  compute()       — 返回结构化统计 dict（单年）
  auto_findings() — 汇总三年统计，生成 3 条 findings list
"""
from __future__ import annotations

from datetime import date
from typing import List

import pandas as pd


# ── 路径统计 ──────────────────────────────────────────────────────────────────

def compute(trades, trading_days: List[date], bars_by_date: dict, window: int = 20) -> dict | None:
    """计算买入后 window 个交易日的路径统计，返回 dict。

    Returns None 如果 trades 为空。

    返回字段：
      n                 — 有效交易笔数
      up_median         — 最大上涨中位数（小数，非百分比）
      dd_median         — 最大回撤中位数（负数）
      dd_lt3_pct        — 先跌超 3% 的交易占比
      dd_lt5_pct        — 先跌超 5% 的交易占比
      dd_first_pct      — 最低点先于最高点出现的占比（先跌后涨）
      stuck_pct         — 持续下跌股：最大涨<2%且最大跌>5%
      up_gt5_pct        — 最大涨幅>5% 的交易占比
    """
    if not trades:
        return None

    day_index = {d: i for i, d in enumerate(trading_days)}
    records = []

    for t in trades:
        idx = day_index.get(t.buy_date)
        if idx is None or t.buy_price <= 0:
            continue
        future_days = trading_days[idx: idx + window]

        highs, lows = [], []
        for d in future_days:
            day_df = bars_by_date.get(d.strftime("%Y-%m-%d"))
            if day_df is not None and t.code in day_df.index:
                r = day_df.loc[t.code]
                highs.append(float(r["high"]))
                lows.append(float(r["low"]))

        if not highs:
            continue

        max_high = max(highs)
        min_low  = min(lows)
        max_up   = (max_high - t.buy_price) / t.buy_price
        max_dd   = (min_low  - t.buy_price) / t.buy_price

        argmin = next(i for i, v in enumerate(lows)  if v == min_low)
        argmax = next(i for i, v in enumerate(highs) if v == max_high)
        dd_first = argmin < argmax

        records.append((max_up, max_dd, dd_first))

    if not records:
        return None

    n   = len(records)
    ups = pd.Series([r[0] for r in records])
    dds = pd.Series([r[1] for r in records])

    dd_first_n = sum(r[2] for r in records)
    stuck_n    = sum(1 for (up, dd, _) in records if up < 0.02 and dd < -0.05)

    return {
        "n":            n,
        "up_median":    float(ups.median()),
        "dd_median":    float(dds.median()),
        "dd_lt3_pct":   float((dds < -0.03).mean()),
        "dd_lt5_pct":   float((dds < -0.05).mean()),
        "dd_first_pct": dd_first_n / n,
        "stuck_pct":    stuck_n / n,
        "up_gt5_pct":   float((ups > 0.05).mean()),
    }


# ── auto_findings ─────────────────────────────────────────────────────────────

def auto_findings(
    path_stats_list: list[dict | None],
    metrics_list: list[dict],
    passed: bool,
    rolling_summary: dict | None = None,
    permutation_result: dict | None = None,
) -> list[dict]:
    """根据三年路径统计 + metrics 自动生成 3 条 findings。

    Args:
        path_stats_list:    [train_stats, val_stats, test_stats]，元素可为 None
        metrics_list:       [train_metrics, val_metrics, test_metrics]
        passed:             策略是否通过验证（影响措辞）
        rolling_summary:    Walk-Forward 汇总，有则用于 Finding 3
        permutation_result: Permutation Test 结果，有则附在 Finding 1 描述中

    Returns:
        findings list，格式与 StrategyConfig.findings 一致：
        [{"number": str, "color": str, "label": str, "desc": str}]
    """
    # ── Finding 1：三年胜率一致性 + 交易次数警告 + 随机化检验结果 ────────────
    win_rates   = [m.get("win_rate", 0) for m in metrics_list]
    trade_counts = [int(m.get("trade_count", 0)) for m in metrics_list]
    avg_wr  = sum(win_rates) / len(win_rates)
    wr_strs = "/".join(f"{w:.0%}" for w in win_rates)
    min_trades = min(trade_counts)

    if avg_wr < 0.45:
        wr_color = "red"
    elif avg_wr < 0.55:
        wr_color = "orange"
    else:
        wr_color = "amber"

    # 基础描述
    if avg_wr < 0.50:
        wr_base = f"熊市/震荡/牛市 {wr_strs}，三年均未超过50%，负期望无法靠参数调优解决"
    else:
        wr_base = f"熊市/震荡/牛市 {wr_strs}，三年均超过50%，信号具备统计优势"

    # 交易次数警告
    if min_trades < 30:
        wr_base += f"；⚠️ 最少一段仅{min_trades}笔交易，统计置信度不足"

    # 随机化检验附注
    if permutation_result is not None:
        pct = permutation_result["percentile"]
        if pct <= 0.05:
            wr_base += f"；随机化检验：策略显著差于随机基准（p={1-pct:.0%}）"
        elif pct >= 0.95:
            wr_base += f"；随机化检验：策略显著优于随机基准（p={pct:.0%}）"
        else:
            wr_base += f"；随机化检验：结果未达统计显著（百分位{pct:.0%}）"

    finding_1 = {
        "number": f"{avg_wr:.0%}",
        "color":  wr_color,
        "label":  "三年平均胜率",
        "desc":   wr_base,
    }

    # ── Finding 2：路径下行风险（从三年均值）────────────────────────────────
    valid_stats = [s for s in path_stats_list if s is not None]

    if valid_stats:
        avg_dd_lt3  = sum(s["dd_lt3_pct"]   for s in valid_stats) / len(valid_stats)
        avg_dd_first = sum(s["dd_first_pct"] for s in valid_stats) / len(valid_stats)

        if avg_dd_lt3 >= 0.60:
            dd_color = "orange"
        else:
            dd_color = "amber"

        finding_2 = {
            "number": f"{avg_dd_lt3:.0%}",
            "color":  dd_color,
            "label":  "先经历超过3%下跌",
            "desc":   f"买入后持仓期内，{avg_dd_lt3:.0%}的交易会先跌破3%才可能反弹（先跌后涨陷阱）",
        }
    else:
        # 无路径数据时用年化收益作为 Finding 2
        annuals = [m.get("annual_return", 0) for m in metrics_list]
        worst   = min(annuals)
        finding_2 = {
            "number": f"{worst:+.0%}",
            "color":  "red" if worst < 0 else "amber",
            "label":  "最差年年化收益",
            "desc":   f"三年中最差的一年年化收益为 {worst:+.1%}",
        }

    # ── Finding 3：滚动窗口通过率（优先）/ 持续下跌股 / 夏普比率 ────────────
    if rolling_summary is not None:
        n_w   = rolling_summary["n_windows"]
        n_p   = rolling_summary["n_passed"]
        pr    = rolling_summary["pass_rate"]
        if passed:
            color3 = "amber" if pr < 0.80 else "orange"
            desc3  = (
                f"{n_w} 个时间窗口中 {n_p} 个通过（胜率≥50%且年化≥0），"
                f"通过率 {pr:.0%}，策略在不同市场环境下{'稳定' if pr >= 0.70 else '部分'}有效"
            )
        else:
            color3 = "red" if pr < 0.30 else "amber"
            desc3  = (
                f"{n_w} 个时间窗口中仅 {n_p} 个通过，"
                f"通过率 {pr:.0%}——策略在绝大多数市场环境下均告失败"
            )
        finding_3 = {
            "number": f"{pr:.0%}",
            "color":  color3,
            "label":  "滚动窗口通过率",
            "desc":   desc3,
        }
    elif valid_stats:
        avg_stuck = sum(s["stuck_pct"] for s in valid_stats) / len(valid_stats)
        finding_3 = {
            "number": f"{avg_stuck:.0%}",
            "color":  "amber" if avg_stuck >= 0.20 else "orange",
            "label":  "持续下跌股",
            "desc":   f"{avg_stuck:.0%}的交易最大涨幅<2%且最大跌幅>5%，止损也救不了",
        }
    else:
        sharpes = [m.get("sharpe_ratio", 0) for m in metrics_list]
        avg_sh  = sum(sharpes) / len(sharpes)
        finding_3 = {
            "number": f"{avg_sh:.1f}",
            "color":  "red" if avg_sh < 0 else "amber",
            "label":  "三年平均夏普比率",
            "desc":   f"夏普比率 {avg_sh:.2f}，{'风险调整后收益为负' if avg_sh < 0 else '风险调整后收益为正'}",
        }

    return [finding_1, finding_2, finding_3]
