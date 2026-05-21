"""前向收益卡片生成器。

给定信号函数和价格数据，计算买入后 N 日的前向收益统计量，
渲染 3 张标准卡片（曲线 / 胜率 / 结论），输出合并 HTML。
持仓周期可配置：短期策略 5 日，中期策略 20-30 日。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Callable, Optional

import numpy as np
from jinja2 import Environment, FileSystemLoader

_TEMPLATES_DIR = Path(__file__).parent / "templates"
TARGET_YEARS = {"2022", "2023", "2024"}


# ── 显示日期选取 ──────────────────────────────────────────────────────────────

def _display_days(max_hold_days: int) -> list[int]:
    """返回在表格/图表中展示的关键天数列表（最多 8 个）。

    ≤ 5 日：全部显示
    6–10 日：1, 3, 5, max（最多保留关键节点）
    11–20 日：1, 3, 5, 10, 15, 20
    21–30 日：1, 3, 5, 10, 15, 20, 25, 30
    其他：每隔 max//6 取一个节点
    """
    if max_hold_days <= 5:
        return list(range(1, max_hold_days + 1))
    if max_hold_days <= 10:
        candidates = [1, 3, 5, max_hold_days]
        return sorted(set(d for d in candidates if d <= max_hold_days))
    # 固定节点：1, 3, 5，然后每 5 日一个里程碑
    milestones = {1, 3, 5}
    d = 10
    while d <= max_hold_days:
        milestones.add(d)
        d += 5
    return sorted(milestones)[:7]  # 最多 7 个，防止 Card 2 grid 溢出


def _chart_x_labels(max_hold_days: int, display_days: list[int]) -> list[str]:
    """生成折线图 X 轴标签（买入日 + 全部天数），非关键日用空串。"""
    labels = ["买入日"]
    disp_set = set(display_days)
    for d in range(1, max_hold_days + 1):
        labels.append(f"第{d}日" if d in disp_set else "")
    return labels


# ── 前向收益计算 ──────────────────────────────────────────────────────────────

def compute_forward_returns(
    signal_fn: Callable,
    trading_days: list,
    bars_by_date: dict,
    max_hold_days: int = 5,
) -> list[dict]:
    """扫描所有信号日，返回前向收益记录列表。

    每条记录：{"year": "2022", "returns": [r_day1, ..., r_dayN]}
    以 T+1 开盘价为基准，r_i = 第 i 个交易日收盘价累计收益率(%)。
    """
    day_index = {d: i for i, d in enumerate(trading_days)}
    records = []

    for day in trading_days:
        yr = str(day.year)
        if yr not in TARGET_YEARS:
            continue

        sigs = signal_fn(day)
        if not sigs:
            continue

        idx = day_index[day]
        if idx + max_hold_days + 1 >= len(trading_days):
            continue

        for sig in sigs:
            code = sig.code
            entry_day = trading_days[idx + 1]
            entry_df = bars_by_date.get(entry_day.strftime("%Y-%m-%d"))
            if entry_df is None or code not in entry_df.index:
                continue
            try:
                entry_price = float(entry_df.loc[code, "open"])
                if entry_price <= 0:
                    continue
            except (TypeError, KeyError, ValueError):
                continue

            rets = []
            valid = True
            for d in range(1, max_hold_days + 1):
                future_day = trading_days[idx + 1 + d]
                fdf = bars_by_date.get(future_day.strftime("%Y-%m-%d"))
                if fdf is None or code not in fdf.index:
                    valid = False
                    break
                try:
                    close = float(fdf.loc[code, "close"])
                    rets.append((close / entry_price - 1) * 100)
                except (TypeError, KeyError, ValueError):
                    valid = False
                    break

            if valid and len(rets) == max_hold_days:
                records.append({"year": yr, "returns": rets})

    return records


def _compute_stats(records: list[dict]) -> Optional[dict]:
    if not records:
        return None
    arr = np.array([r["returns"] for r in records])
    n = len(arr)
    return {
        "n": n,
        "mean": arr.mean(axis=0),
        "std": arr.std(axis=0),
        "p25": np.percentile(arr, 25, axis=0),
        "p75": np.percentile(arr, 75, axis=0),
        "win_rate": (arr > 0).mean(axis=0) * 100,
    }


# ── 辅助格式化 ────────────────────────────────────────────────────────────────

def _j(arr, prepend_zero: bool = False) -> str:
    lst = [round(float(v), 3) for v in arr]
    if prepend_zero:
        lst = [0.0] + lst
    return json.dumps(lst)


def _j_at(arr, days: list[int]) -> str:
    """取 days（1-based）对应索引的值，返回 JSON。"""
    return json.dumps([round(float(arr[d - 1]), 3) for d in days])


def _pct(v: float) -> str:
    return f"{v:+.2f}%"


def _key_finding(stat_all: dict, best_day: int, best_ret: float, max_hold_days: int) -> str:
    wr = float(stat_all["win_rate"][best_day - 1])
    last_mean = float(stat_all["mean"][-1])
    if best_ret > 0.5 and wr >= 50:
        return (
            f"信号在<strong>第 {best_day} 日</strong>显示明显正向 alpha "
            f"（均值 {_pct(best_ret)}，上涨概率 {wr:.0f}%）。"
            f"建议以第 {best_day} 日收盘为参考卖点。"
        )
    elif best_ret > 0:
        return (
            f"最优持有天数为<strong>第 {best_day} 日</strong>（均值 {_pct(best_ret)}），"
            f"但上涨概率 {wr:.0f}% 未能突破 50% 基准线，"
            f"alpha 统计上不显著，信号选股能力存疑。"
        )
    else:
        return (
            f"全部 {max_hold_days} 个持有周期均值均为负，"
            f"第 {max_hold_days} 日均值 {_pct(last_mean)}，"
            f"上涨概率持续低于 50%。"
            f"<strong>信号本身不具备有效选股能力</strong>，"
            f"问题出在信号质量，而非卖点设置。"
        )


def _build_stat_rows(stat_all: dict, days: list[int], best_day: int) -> list[dict]:
    """按 days（1-based）构建统计行列表，供 Card 2 & 3 模板使用。"""
    return [
        {
            "day": f"第{d}日",
            "mean": _pct(float(stat_all["mean"][d - 1])),
            "win_rate": f"{float(stat_all['win_rate'][d - 1]):.0f}%",
            "p25": _pct(float(stat_all["p25"][d - 1])),
            "p75": _pct(float(stat_all["p75"][d - 1])),
            "is_best": d == best_day,
            "is_pos": float(stat_all["mean"][d - 1]) > 0,
            "wr_above50": float(stat_all["win_rate"][d - 1]) >= 50,
            "p25_pos": float(stat_all["p25"][d - 1]) > 0,
            "p75_pos": float(stat_all["p75"][d - 1]) > 0,
        }
        for d in days
    ]


# ── 模板渲染 ──────────────────────────────────────────────────────────────────

def _render(name: str, ctx: dict) -> str:
    env = Environment(loader=FileSystemLoader(str(_TEMPLATES_DIR)), autoescape=False)
    return env.get_template(name).render(**ctx)


# ── 主入口 ────────────────────────────────────────────────────────────────────

def generate_forward_return_cards(
    signal_fn: Callable,
    trading_days: list,
    bars_by_date: dict,
    issue_num: int,
    strategy_name: str,
    output_path: str,
    max_hold_days: int = 5,
    auto_open: bool = False,
) -> str:
    """计算前向收益并生成 3 张卡片 HTML。

    Args:
        max_hold_days: 追踪的最大持仓天数，短期策略用 5，中期策略用 10-30。

    Returns:
        写出的 HTML 文件路径。
    """
    from content.xiaohongshu.cards import _combine_cards

    # ── 计算统计量 ────────────────────────────────────────────────────────────
    records = compute_forward_returns(signal_fn, trading_days, bars_by_date, max_hold_days)
    stat_all = _compute_stats(records)
    if stat_all is None:
        raise ValueError("无有效信号，无法生成前向收益卡片。")

    stat_yr = {
        yr: _compute_stats([r for r in records if r["year"] == yr])
        for yr in ("2022", "2023", "2024")
    }

    best_day = int(np.argmax(stat_all["mean"])) + 1
    best_ret = float(stat_all["mean"][best_day - 1])

    # ── 关键显示天数 ──────────────────────────────────────────────────────────
    disp_days = _display_days(max_hold_days)
    x_labels  = _chart_x_labels(max_hold_days, disp_days)
    stat_rows = _build_stat_rows(stat_all, disp_days, best_day)

    # ── Card 1：前向收益曲线（传入全部天数数据，X轴仅标关键天）────────────────
    card1 = _render("fwd_curve_card.html", {
        "issue_num": issue_num,
        "strategy_name": strategy_name,
        "n_signals": stat_all["n"],
        "n2022": stat_yr["2022"]["n"] if stat_yr["2022"] else 0,
        "n2023": stat_yr["2023"]["n"] if stat_yr["2023"] else 0,
        "n2024": stat_yr["2024"]["n"] if stat_yr["2024"] else 0,
        "best_day": best_day,
        "best_return": _pct(best_ret),
        "x_labels_json": json.dumps(x_labels),
        "mean_json": _j(stat_all["mean"], prepend_zero=True),
        "p25_json":  _j(stat_all["p25"],  prepend_zero=True),
        "p75_json":  _j(stat_all["p75"],  prepend_zero=True),
        "yr2022_json": _j(stat_yr["2022"]["mean"], True) if stat_yr["2022"] else "null",
        "yr2023_json": _j(stat_yr["2023"]["mean"], True) if stat_yr["2023"] else "null",
        "yr2024_json": _j(stat_yr["2024"]["mean"], True) if stat_yr["2024"] else "null",
    })

    # ── Card 2：胜率柱状图（仅展示关键天）────────────────────────────────────
    # 柱状图 x 轴标签 & 数据只取 disp_days，避免 30 根柱子过密
    wr_labels = [f"第{d}日" for d in disp_days]
    card2 = _render("fwd_winrate_card.html", {
        "issue_num": issue_num,
        "strategy_name": strategy_name,
        "n_signals": stat_all["n"],
        "stat_rows": stat_rows,
        "n_disp": len(disp_days),                    # 控制 grid 列数
        "wr_labels_json": json.dumps(wr_labels),
        "wr_overall_json": _j_at(stat_all["win_rate"], disp_days),
        "wr_2022_json": _j_at(stat_yr["2022"]["win_rate"], disp_days) if stat_yr["2022"] else "null",
        "wr_2023_json": _j_at(stat_yr["2023"]["win_rate"], disp_days) if stat_yr["2023"] else "null",
        "wr_2024_json": _j_at(stat_yr["2024"]["win_rate"], disp_days) if stat_yr["2024"] else "null",
    })

    # ── Card 3：结论 ──────────────────────────────────────────────────────────
    is_passing = best_ret > 0 and float(stat_all["win_rate"][best_day - 1]) >= 50
    if is_passing:
        verdict_text = f"第 {best_day} 日收盘"
        verdict_sub  = f"均值 {_pct(best_ret)} · 胜率 {float(stat_all['win_rate'][best_day-1]):.0f}%"
    else:
        verdict_text = "信号无 Alpha"
        verdict_sub  = f"最优均值仅 {_pct(best_ret)} · 胜率 {float(stat_all['win_rate'][best_day-1]):.0f}%"

    card3 = _render("fwd_conclusion_card.html", {
        "issue_num": issue_num,
        "strategy_name": strategy_name,
        "n_signals": stat_all["n"],
        "is_passing": is_passing,
        "verdict_text": verdict_text,
        "verdict_sub": verdict_sub,
        "stat_rows": stat_rows,
        "key_finding": _key_finding(stat_all, best_day, best_ret, max_hold_days),
    })

    # ── 合并输出 ──────────────────────────────────────────────────────────────
    labels = ["前向收益曲线 · 第①张", "胜率诊断 · 第②张", "卖点结论 · 第③张"]
    combined = _combine_cards([card1, card2, card3], labels=labels)

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(combined, encoding="utf-8")

    if auto_open:
        import webbrowser
        webbrowser.open(str(out))

    return str(out)
