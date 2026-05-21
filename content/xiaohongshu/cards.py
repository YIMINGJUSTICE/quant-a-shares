"""社媒策略体检卡生成器。

从 BacktestResult 提取数据，渲染 Jinja2 HTML 模板，输出可截图的单文件 HTML。
每张卡片固定宽 390px，在浏览器中逐张截图发帖。
"""
from __future__ import annotations

import json
import webbrowser
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd
from jinja2 import Environment, FileSystemLoader

from backtest import BacktestResult

_TEMPLATES_DIR = Path(__file__).parent / "templates"


# ── 辅助函数 ─────────────────────────────────────────────────────────────────

def _fmt_pct(v: float) -> str:
    """格式化百分比，正数带+号。"""
    if v == 0:
        return "0.0%"
    return f"{v * 100:+.1f}%"


def _nav_to_json(nav: pd.Series) -> str:
    """净值 Series → JSON 数组字符串，空时返回 '[]'。"""
    if nav is None or nav.empty:
        return "[]"
    return json.dumps([round(float(v), 4) for v in nav.values])


def _load_comparison_nav_json(comparison_key: str) -> str:
    """从对照策略已生成的 cards.html 中抽取嵌入的 nav_data_json。

    用于数据卡叠加对照策略的 NAV 曲线（A/B 视觉对比）。
    若未找到对应文件或解析失败，返回 '[]' 表示不画对照线。
    """
    if not comparison_key:
        return "[]"
    import re, glob
    matches = glob.glob(f"output/ep*-{comparison_key}/cards.html")
    if not matches:
        return "[]"
    try:
        text = Path(matches[0]).read_text(encoding="utf-8")
    except OSError:
        return "[]"
    # 匹配 `const data = [...]`，注意只匹配数据卡里第一个 data
    m = re.search(r'const data\s*=\s*(\[[\d.,e\s\-]+\])', text)
    if not m:
        return "[]"
    return m.group(1)


def _nav_year_breaks_json(combined_nav: pd.Series) -> str:
    """从合并 NAV 中提取年份区间，供图表年份背景色带使用。

    返回 JSON 数组，每项：{"start": int, "end": int, "label": str, "color": str}
    start/end 为 combined_nav 的索引位置（0-based）。
    """
    if combined_nav is None or combined_nav.empty:
        return "[]"
    # 按年分组，取每年的起止索引
    year_colors = {0: "rgba(255,59,48,0.05)", 1: "rgba(142,142,147,0.06)", 2: "rgba(48,209,88,0.05)"}
    bands = []
    idx_list = list(range(len(combined_nav)))
    dates = [
        (i.date() if hasattr(i, "date") else i)
        for i in combined_nav.index
    ]
    years_seen: list[int] = []
    for i, d in enumerate(dates):
        if not years_seen or d.year != years_seen[-1]:
            years_seen.append(d.year)
    for rank, year in enumerate(years_seen):
        year_indices = [i for i, d in enumerate(dates) if d.year == year]
        if not year_indices:
            continue
        bands.append({
            "start": year_indices[0],
            "end":   year_indices[-1],
            "label": str(year),
            "color": year_colors.get(rank, "rgba(0,0,0,0.03)"),
        })
    import json as _json
    return _json.dumps(bands)


def _chain_nav(*nav_series: pd.Series) -> pd.Series:
    """将多段 NAV 首尾衔接：每段乘以上一段末尾净值，形成连续曲线。"""
    parts = []
    scale = 1.0
    for nav in nav_series:
        if nav is None or nav.empty:
            continue
        scaled = nav * scale
        parts.append(scaled)
        scale = float(scaled.iloc[-1])
    if not parts:
        return pd.Series(dtype=float)
    return pd.concat(parts)


def _nav_labels_json(nav: pd.Series) -> str:
    """日期 Series 索引 → 标签 JSON，空时返回 '[]'。

    跨年数据：每年1月显示"YYYY年"，其余奇数月显示"M月"。
    单年数据：每两个月显示一个月份标签（奇数月）。
    """
    if nav is None or nav.empty:
        return "[]"
    labels = [""] * len(nav)
    seen: set = set()  # (year, month) 去重
    years_in_data = {
        (idx.date() if hasattr(idx, "date") else idx).year
        for idx in nav.index
    }
    multi_year = len(years_in_data) > 1
    for i, idx in enumerate(nav.index):
        d = idx.date() if hasattr(idx, "date") else idx
        key = (d.year, d.month)
        if key in seen:
            continue
        if multi_year:
            # 跨年模式：1月显示年份，其余奇数月显示月份
            if d.month == 1:
                labels[i] = f"{d.year}年"
                seen.add(key)
            elif d.month % 2 == 1:
                labels[i] = f"{d.month}月"
                seen.add(key)
        else:
            # 单年模式：奇数月显示月份
            if d.month % 2 == 1:
                labels[i] = d.strftime("%-m月")
                seen.add(key)
    return json.dumps(labels)


def _extract_card_data(result: BacktestResult, years: float) -> dict:
    """从 BacktestResult 提取模板所需数据。"""
    m = result.metrics
    n_trades = int(m.get("trade_count", 0))
    win_rate = m.get("win_rate", 0)
    annual = m.get("annual_return", 0)
    drawdown = m.get("max_drawdown", 0)
    sharpe = m.get("sharpe_ratio", 0)

    if n_trades > 0:
        avg_win_rate = f"{win_rate * 100:.0f}%"
    else:
        avg_win_rate = "N/A"

    if years > 0 and n_trades > 0:
        trades_per_year = f"~{round(n_trades / years)}"
    else:
        trades_per_year = "N/A"

    return {
        "win_rate_pct": avg_win_rate,
        "avg_win_rate": avg_win_rate,
        "annual_return_pct": _fmt_pct(annual),
        "max_drawdown_pct": _fmt_pct(-abs(drawdown)),   # 强制负号
        "max_drawdown": _fmt_pct(-abs(drawdown)),
        "sharpe": f"{sharpe:.1f}",
        "trades_per_year": trades_per_year,
        "nav_data_json": _nav_to_json(result.daily_nav),
        "nav_labels_json": _nav_labels_json(result.daily_nav),
        "is_bad_wr": win_rate < 0.50,
        "is_bad_annual": annual < 0,
        "is_bad_dd": drawdown > 0.10,
        "is_bad_sharpe": sharpe < 0,
    }


def _worst_annual(results: list[BacktestResult]) -> str:
    """三段结果中最差年化收益。"""
    values = [r.metrics.get("annual_return", 0) for r in results]
    return _fmt_pct(min(values))


def generate_rolling_panel(
    window_results: list,
    summary: dict,
    strategy_name: str,
    window_months: int,
    step_months: int,
    start: str,
    end: str,
    output_path: str,
    auto_open: bool = True,
) -> str:
    """生成滚动窗口验证面板 HTML，返回输出文件绝对路径。"""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    html = _render("rolling_panel.html", {
        "strategy_name":   strategy_name,
        "window_months":   window_months,
        "step_months":     step_months,
        "start":           start,
        "end":             end,
        "n_windows":       summary["n_windows"],
        "n_passed":        summary["n_passed"],
        "pass_rate":       summary["pass_rate"],
        "wr_mean":         summary["wr_mean"],
        "wr_std":          summary["wr_std"],
        "wr_min":          summary["wr_min"],
        "wr_max":          summary["wr_max"],
        "ar_mean":         summary["ar_mean"],
        "ar_std":          summary["ar_std"],
        "ar_positive_pct": summary["ar_positive_pct"],
        "windows":         window_results,
    })
    out.write_text(html, encoding="utf-8")
    if auto_open:
        webbrowser.open(out.resolve().as_uri())
    return str(out.resolve())


# ── 模板渲染 ──────────────────────────────────────────────────────────────────

def _render(template_name: str, context: dict) -> str:
    env = Environment(
        loader=FileSystemLoader(str(_TEMPLATES_DIR)),
        autoescape=False,        # HTML 模板，insight 含原始 HTML 标签
    )
    tmpl = env.get_template(template_name)
    return tmpl.render(**context)


# ── 公开 API ──────────────────────────────────────────────────────────────────

def generate_analysis_panel(
    result_train: BacktestResult,
    result_val: BacktestResult,
    result_test: BacktestResult,
    signal_type: str,
    strategy_name: str,
    strategy_conditions: str,
    passed: bool,
    issue_num: int,
    output_path: str,
    auto_open: bool = True,
) -> str:
    """生成策略分析面板 HTML（内部分析用，非社媒），返回输出文件绝对路径。"""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    nav_len = len(result_test.daily_nav) if result_test.daily_nav is not None else 0
    years = nav_len / 252 if nav_len > 0 else 1.0

    train_d = _extract_card_data(result_train, years)
    val_d   = _extract_card_data(result_val,   years)
    test_d  = _extract_card_data(result_test,  years)

    def _year_nav_data(result: BacktestResult) -> tuple[str, str]:
        return _nav_to_json(result.daily_nav), _nav_labels_json(result.daily_nav)

    t1_nav, t1_labels = _year_nav_data(result_train)
    t2_nav, t2_labels = _year_nav_data(result_val)
    t3_nav, t3_labels = _year_nav_data(result_test)

    html = _render("analysis_panel.html", {
        "signal_type": signal_type,
        "strategy_name": strategy_name,
        "strategy_conditions": strategy_conditions,
        "passed": passed,
        "issue_num": issue_num,
        "year_1_label": "2022 · 训练集",
        "year_1_annual": train_d["annual_return_pct"],
        "year_1_wr": train_d["avg_win_rate"],
        "year_1_bad": train_d["is_bad_annual"],
        "year_1_nav_data": t1_nav,
        "year_1_nav_labels": t1_labels,
        "year_2_label": "2023 · 验证集",
        "year_2_annual": val_d["annual_return_pct"],
        "year_2_wr": val_d["avg_win_rate"],
        "year_2_bad": val_d["is_bad_annual"],
        "year_2_nav_data": t2_nav,
        "year_2_nav_labels": t2_labels,
        "year_3_label": "2024 · 测试集",
        "year_3_annual": test_d["annual_return_pct"],
        "year_3_wr": test_d["avg_win_rate"],
        "year_3_bad": test_d["is_bad_annual"],
        "year_3_nav_data": t3_nav,
        "year_3_nav_labels": t3_labels,
        "avg_win_rate": test_d["avg_win_rate"],
        "max_drawdown": test_d["max_drawdown"],
        "sharpe": test_d["sharpe"],
        "trades_per_year": test_d["trades_per_year"],
        "is_bad_wr": test_d["is_bad_wr"],
        "is_bad_dd": test_d["is_bad_dd"],
        "is_bad_sharpe": test_d["is_bad_sharpe"],
        "data_source": "2022-2024",
        "universe": "沪深主板 100-500亿市值",
    })

    out.write_text(html, encoding="utf-8")
    if auto_open:
        webbrowser.open(out.resolve().as_uri())
    return str(out.resolve())

def _benchmark_chained_nav(
    index_bars: pd.DataFrame,
    result_train: BacktestResult,
    result_val: BacktestResult,
    result_test: BacktestResult,
) -> pd.Series:
    """将指数日线转换为与策略 NAV 对齐的链式累积净值（从1.0开始）。

    index_bars 格式：pd.DatetimeIndex 为行索引，含 close 列（get_index_bars 返回格式）。
    按照 _chain_nav() 相同的首尾衔接方式将三段拼接，确保基准线与策略线共用同一 X 轴。
    对于策略有记录但指数缺失的交易日，向前填充。
    """
    if index_bars is None or index_bars.empty:
        return pd.Series(dtype=float)

    parts: list[pd.Series] = []
    scale = 1.0

    for result in (result_train, result_val, result_test):
        nav = result.daily_nav
        if nav is None or nav.empty:
            continue

        nav_start = pd.Timestamp(nav.index[0])
        nav_end   = pd.Timestamp(nav.index[-1])

        # index_bars 的行索引是 pd.Timestamp（date 列已设为 index）
        seg_close = index_bars["close"].sort_index()
        seg_close = seg_close[(seg_close.index >= nav_start) & (seg_close.index <= nav_end)]
        if seg_close.empty:
            continue

        # 从 close 价格计算累积净值，首日归一化为 scale
        closes = seg_close.values.astype(float)
        cum    = np.empty(len(closes))
        cum[0] = scale
        if len(closes) > 1:
            cum[1:] = scale * np.cumprod(closes[1:] / closes[:-1])
        bench = pd.Series(cum, index=seg_close.index)

        # 对齐到策略 NAV 的日期索引，填补指数缺失的交易日
        bench = bench.reindex(nav.index, method="ffill")
        parts.append(bench)
        scale = float(bench.iloc[-1])

    if not parts:
        return pd.Series(dtype=float)
    return pd.concat(parts)


def generate_explainer_card(
    explainer_title: str,
    explainer_body: str,
    chart_type: str,
    chart_label: str = "",
) -> str:
    """渲染扫盲页 HTML 字符串（不写文件）。"""
    return _render("explainer_card.html", {
        "explainer_title": explainer_title,
        "explainer_body":  explainer_body,
        "chart_type":      chart_type,
        "chart_label":     chart_label or "示意图",
    })


def generate_disclaimer_card(
    upcoming_1_name: str = "",
    upcoming_1_teaser: str = "",
    upcoming_1_emoji: str = "📊",
    upcoming_2_name: str = "",
    upcoming_2_teaser: str = "",
    upcoming_2_emoji: str = "📈",
) -> str:
    """渲染免责声明页 HTML 字符串（不写文件）。"""
    return _render("disclaimer_card.html", {
        "upcoming_1_name":   upcoming_1_name,
        "upcoming_1_teaser": upcoming_1_teaser,
        "upcoming_1_emoji":  upcoming_1_emoji,
        "upcoming_2_name":   upcoming_2_name,
        "upcoming_2_teaser": upcoming_2_teaser,
        "upcoming_2_emoji":  upcoming_2_emoji,
    })


def generate_social_cards(
    result_train: BacktestResult,
    result_val: BacktestResult,
    result_test: BacktestResult,
    signal_type: str,
    strategy_name: str,
    strategy_conditions: str,
    passed: bool,
    insight: str,
    cover_type: str,
    issue_num: int,
    output_path: str,
    auto_open: bool = True,
    # cover_type="b" 专用
    cover_b_strategy_1_name: str = "",
    cover_b_strategy_1_result: str = "",
    cover_b_strategy_1_pass: bool = False,
    cover_b_strategy_2_name: str = "",
    cover_b_strategy_2_result: str = "",
    cover_b_strategy_2_pass: bool = False,
    # cover_type="c" 专用
    cover_description: str = "",
    cover_hook_lines: list | None = None,
    # 结论卡专用
    insight_title: str = "",
    summary: str = "",
    findings: list | None = None,
    # 数据卡图表副标题（策略专用，如打板说明）
    nav_chart_subtitle: str = "",
    # 上证指数基准线（可选，传 None 则不显示）
    benchmark_bars: Optional[pd.DataFrame] = None,
    # 扫盲页（可选，传空字符串则跳过）
    explainer_title: str = "",
    explainer_body: str = "",
    explainer_chart_type: str = "",
    explainer_chart_label: str = "",
    # 额外卡片（如多持仓期对比），插入在数据卡之后，已渲染的 HTML 字符串
    extra_card_html: str = "",
    # 对照策略（NAV 图叠加虚线对照），从 output/ep{NN}-{key}/cards.html 抽取
    comparison_strategy_key: str = "",
    comparison_label: str = "",
    # 免责声明页下期预告
    upcoming_1_name: str = "",
    upcoming_1_teaser: str = "",
    upcoming_1_emoji: str = "📊",
    upcoming_2_name: str = "",
    upcoming_2_teaser: str = "",
    upcoming_2_emoji: str = "📈",
) -> str:
    """生成五张社媒卡片 HTML（封面+扫盲+数据+结论+免责声明），返回输出文件绝对路径。

    若未传入扫盲页参数（explainer_title 为空），则退回三张卡片兼容模式。
    """
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    nav_len = len(result_test.daily_nav) if result_test.daily_nav is not None else 0
    years   = nav_len / 252 if nav_len > 0 else 1.0

    train_d = _extract_card_data(result_train, years)
    val_d   = _extract_card_data(result_val,   years)
    test_d  = _extract_card_data(result_test,  years)
    # A 股颜色: 红涨绿跌（与欧美/加密相反）
    # passed=True  → 策略赚 → 红色 #FF3B30
    # passed=False → 策略亏 → 绿色 #30D158
    nav_color = "#FF3B30" if passed else "#30D158"

    # 三段 NAV 首尾衔接，用于数据卡收益曲线
    combined_nav = _chain_nav(result_train.daily_nav, result_val.daily_nav, result_test.daily_nav)

    # 上证指数基准线（与策略 NAV 对齐，3段链式）
    benchmark_nav = _benchmark_chained_nav(
        benchmark_bars, result_train, result_val, result_test
    ) if benchmark_bars is not None else pd.Series(dtype=float)
    benchmark_nav_json = _nav_to_json(benchmark_nav)

    # 图表标题：有多年数据时显示年份范围
    years_in_nav = sorted({
        (idx.date() if hasattr(idx, "date") else idx).year
        for idx in combined_nav.index
    }) if not combined_nav.empty else []
    if len(years_in_nav) >= 2:
        nav_chart_title = f"净值曲线 · {years_in_nav[0]}–{years_in_nav[-1]} 三段验证"
    else:
        nav_chart_title = f"净值曲线 · {years_in_nav[0] if years_in_nav else ''} 样本外"
    if not nav_chart_subtitle:
        nav_chart_subtitle = "万五手续费 · T+1 买入"

    # ── 1. 封面 ───────────────────────────────────────────────────────────────
    if cover_type == "c":
        cover_html = _render("cover_c.html", {
            "issue_num": issue_num,
            "cover_context": cover_description,
            "cover_hook_lines": cover_hook_lines or [],
        })
    else:
        cover_html = _render("cover_b.html", {
            "issue_num": issue_num,
            "strategy_1_name": cover_b_strategy_1_name,
            "strategy_1_result": cover_b_strategy_1_result,
            "strategy_1_pass": cover_b_strategy_1_pass,
            "strategy_2_name": cover_b_strategy_2_name,
            "strategy_2_result": cover_b_strategy_2_result,
            "strategy_2_pass": cover_b_strategy_2_pass,
        })

    # ── 2. 数据卡 ─────────────────────────────────────────────────────────────
    data_html = _render("data_card.html", {
        "signal_type": signal_type,
        "strategy_name": strategy_name,
        "strategy_conditions": strategy_conditions,
        "passed": passed,
        "year_1_label": "2022 熊市",
        "year_1_annual": train_d["annual_return_pct"],
        "year_1_wr": train_d["avg_win_rate"],
        "year_1_bad": train_d["is_bad_annual"],
        "year_2_label": "2023 震荡",
        "year_2_annual": val_d["annual_return_pct"],
        "year_2_wr": val_d["avg_win_rate"],
        "year_2_bad": val_d["is_bad_annual"],
        "year_3_label": "2024 牛市",
        "year_3_annual": test_d["annual_return_pct"],
        "year_3_wr": test_d["avg_win_rate"],
        "year_3_bad": test_d["is_bad_annual"],
        "avg_win_rate": test_d["avg_win_rate"],
        "max_drawdown": test_d["max_drawdown"],
        "sharpe": test_d["sharpe"],
        "trades_per_year": test_d["trades_per_year"],
        "is_bad_wr": test_d["is_bad_wr"],
        "is_bad_dd": test_d["is_bad_dd"],
        "is_bad_sharpe": test_d["is_bad_sharpe"],
        "nav_data_json": _nav_to_json(combined_nav),
        "nav_labels_json": _nav_labels_json(combined_nav),
        "nav_year_breaks_json": _nav_year_breaks_json(combined_nav),
        "nav_chart_title": nav_chart_title,
        "nav_chart_subtitle": nav_chart_subtitle,
        "nav_color": nav_color,
        "benchmark_nav_json": benchmark_nav_json,
        "comparison_nav_json": _load_comparison_nav_json(comparison_strategy_key),
        "comparison_label": comparison_label,
        "data_source": "BaoStock 全量A股 2022-2024",
        "universe": "沪深主板 · 万五手续费",
    })

    # ── 3. 结论卡 ─────────────────────────────────────────────────────────────
    insight_html = _render("insight_card.html", {
        "issue_num": issue_num,
        "insight_title": insight_title or "关键结论",
        "summary": summary or insight,
        "findings": findings or [],
    })

    # ── 4. 扫盲页（第2张，可选）─────────────────────────────────────────────
    if explainer_title:
        explainer_html = generate_explainer_card(
            explainer_title=explainer_title,
            explainer_body=explainer_body,
            chart_type=explainer_chart_type,
            chart_label=explainer_chart_label,
        )
        cards = [cover_html, explainer_html, data_html]
    else:
        cards = [cover_html, data_html]

    # 额外卡片（如多持仓期对比），插在数据卡之后
    if extra_card_html:
        cards.append(extra_card_html)

    cards.append(insight_html)

    # ── 5. 免责声明页（最后一张）─────────────────────────────────────────────
    disclaimer_html = generate_disclaimer_card(
        upcoming_1_name=upcoming_1_name,
        upcoming_1_teaser=upcoming_1_teaser,
        upcoming_1_emoji=upcoming_1_emoji,
        upcoming_2_name=upcoming_2_name,
        upcoming_2_teaser=upcoming_2_teaser,
        upcoming_2_emoji=upcoming_2_emoji,
    )
    cards.append(disclaimer_html)

    # 6张卡片时使用标准策略布局标签
    card_labels = None
    if len(cards) == 6:
        card_labels = [
            "封面 · 第①张",
            "扫盲卡 · 第②张",
            "数据卡 · 第③张",
            "持仓对比 · 第④张",
            "结论卡 · 第⑤张",
            "免责声明 · 第⑥张",
        ]

    combined = _combine_cards(cards, labels=card_labels)
    out.write_text(combined, encoding="utf-8")
    if auto_open:
        webbrowser.open(out.resolve().as_uri())
    return str(out.resolve())


def render_multi_nav_card(
    issue_num: int,
    series_data: list[dict],
    range_days: list[str],
) -> str:
    """渲染多持仓期 NAV 对比卡片，返回 HTML 字符串。

    series_data: [{"label": "持仓1日", "color": "#FF6500", "data": [...], "final": "+xx.x%"}, ...]
    range_days:  ISO 日期列表，与各 series data 长度一致
    """
    import json as _json
    from backtest.multi_hold_nav import make_chart_labels, make_year_breaks

    labels_json     = _json.dumps(make_chart_labels(range_days))
    year_breaks_json = make_year_breaks(range_days)
    series_json     = _json.dumps(series_data)

    return _render("multi_nav_card.html", {
        "issue_num":         issue_num,
        "card_title":        "持仓时间越长，亏损越多？",
        "card_subtitle":     "同一信号 · 不同持仓天数 · 零成本 · 2022–2024 全量A股",
        "series_json":       series_json,
        "labels_json":       labels_json,
        "year_breaks_json":  year_breaks_json,
    })


def generate_social_cards_v2(
    result_train: BacktestResult,
    result_val: BacktestResult,
    result_test: BacktestResult,
    signal_type: str,
    strategy_name: str,
    strategy_conditions: str,
    passed: bool,
    issue_num: int,
    output_path: str,
    auto_open: bool = False,
    # Phase 2 config fields (from StrategyConfig.phase2_*)
    entry_factors: list | None = None,
    joint_logic: str = "",
    entry_timing: str = "T+1 开盘买入",
    universe_desc: str = "沪深主板 · 市值50-500亿",
    signal_exits: list | None = None,
    stop_loss_pct: str = "8%",
    max_hold_days: int = 10,
    priority_items: list | None = None,
    exit_timing: str = "次日开盘",
    combo_title: str = "三年市场环境验证",
    combo_rows: list | None = None,
    combo_conclusion: str = "",
    metrics_title: str = "指标有效性分析",
    benchmark_note: str = "",
    insight_title: str = "",
    summary: str = "",
    findings: list | None = None,
    benchmark_bars=None,
    nav_chart_subtitle: str = "",
    upcoming_1_name: str = "", upcoming_1_teaser: str = "", upcoming_1_emoji: str = "📊",
    upcoming_2_name: str = "", upcoming_2_teaser: str = "", upcoming_2_emoji: str = "📈",
    cover_hook_lines: list | None = None,
    cover_description: str = "",
    comparison_strategy_key: str = "",
    comparison_label: str = "",
    comparison_strategy_key_2: str = "",
    comparison_label_2: str = "",
) -> str:
    """Phase 2 八卡社媒卡片生成器（ep16+）。

    卡片顺序：
      1. 封面（cover_c.html）
      2. 买入条件（entry_card.html）
      3. 卖出条件（exit_card.html）
      4. 因子组合对比（factor_combo_card.html）
      5. 净值曲线图（multi_nav_card.html）
      6. 指标有效性（metrics_card.html）
      7. Findings（insight_card.html）
      8. 免责声明（disclaimer_card.html）
    """
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    results = [result_train, result_val, result_test]
    year_labels = ["2022 熊市", "2023 震荡", "2024 牛市"]

    def _ann(r):
        return r.metrics.get("annual_return", 0.0)

    def _wr(r):
        return r.metrics.get("win_rate", 0.0)

    def _dd(r):
        return r.metrics.get("max_drawdown", 0.0)

    def _sh(r):
        return r.metrics.get("sharpe_ratio", 0.0)

    # ── Card 1: 封面 ────────────────────────────────────────────────────────
    cover_html = _render("cover_c.html", {
        "issue_num": issue_num,
        "cover_context": cover_description,
        "cover_hook_lines": cover_hook_lines or [],
    })

    # ── Card 2: 买入条件 ────────────────────────────────────────────────────
    entry_html = _render("entry_card.html", {
        "issue_num": issue_num,
        "entry_title": strategy_name,
        "factors": entry_factors or [],
        "joint_logic": joint_logic,
        "entry_timing": entry_timing,
        "universe_desc": universe_desc,
    })

    # ── Card 3: 卖出条件 ────────────────────────────────────────────────────
    exit_html = _render("exit_card.html", {
        "issue_num": issue_num,
        "exit_title": "出场规则",
        "signal_exits": signal_exits or [],
        "stop_loss_pct": stop_loss_pct,
        "stop_loss_detail": "次日开盘执行",
        "max_hold_days": max_hold_days,
        "fallback_detail": "防止长期套牢",
        "priority_items": priority_items or [],
        "exit_timing": exit_timing,
    })

    # ── Card 4: 因子组合对比 ────────────────────────────────────────────────
    if combo_rows:
        fc_rows = combo_rows
    else:
        # 自动从回测 metrics 生成年度三段对比
        fc_rows = [
            {
                "label": "年化收益",
                "sublabel": "(越高越好)",
                "is_highlight": True,
                "cells": [{"text": f"{_ann(r)*100:+.1f}%", "positive": _ann(r) > 0} for r in results],
            },
            {
                "label": "历史上涨比例",
                "sublabel": "(>50% 为优)",
                "is_highlight": False,
                "cells": [{"text": f"{_wr(r)*100:.0f}%", "positive": _wr(r) > 0.5} for r in results],
            },
            {
                "label": "最大回撤",
                "sublabel": "(越小越好)",
                "is_highlight": False,
                "cells": [{"text": f"{_dd(r)*100:.1f}%", "positive": _dd(r) < 0.2} for r in results],
            },
            {
                "label": "夏普比率",
                "sublabel": "(>1 为优)",
                "is_highlight": False,
                "cells": [{"text": f"{_sh(r):.2f}", "positive": _sh(r) > 1.0} for r in results],
            },
        ]

    combo_html = _render("factor_combo_card.html", {
        "issue_num": issue_num,
        "card_title": combo_title,
        "year_headers": year_labels,
        "rows": fc_rows,
        "conclusion_text": combo_conclusion,
    })

    # ── Card 5: 净值曲线图 ────────────────────────────────────────────────
    combined_nav = _chain_nav(result_train.daily_nav, result_val.daily_nav, result_test.daily_nav)
    nav_color = "#FF3B30" if passed else "#30D158"
    nav_year_breaks = _nav_year_breaks_json(combined_nav)

    benchmark_nav = _benchmark_chained_nav(
        benchmark_bars, result_train, result_val, result_test
    ) if benchmark_bars is not None else pd.Series(dtype=float)

    # 构造 series_json 格式（multi_nav_card 期望数组）
    # data 为百分比回报率，y轴直接加%显示：(nav - 1) * 100
    def _nav_to_pct(nav_series):
        return [(float(v) - 1) * 100 for v in nav_series]

    def _final_str(pct_list):
        v = pct_list[-1] if pct_list else 0
        return f"{v:+.1f}%"

    def _append_comparison(series, key, label, color):
        nav_json = _load_comparison_nav_json(key)
        if not nav_json or nav_json == "[]":
            return
        try:
            raw = _json.loads(nav_json)
            pct = _nav_to_pct(raw) if raw and max(abs(v) for v in raw if v is not None) <= 2.0 else raw
            series.append({"label": label or key, "color": color, "data": pct, "final": _final_str(pct)})
        except Exception:
            pass

    strategy_pct = _nav_to_pct(combined_nav.tolist())
    labels_list = [str(idx.date() if hasattr(idx, "date") else idx) for idx in combined_nav.index]

    import json as _json
    series_data = [
        {"label": strategy_name, "color": nav_color, "data": strategy_pct, "final": _final_str(strategy_pct)},
    ]
    _append_comparison(series_data, comparison_strategy_key, comparison_label, "#8E8E93")
    _append_comparison(series_data, comparison_strategy_key_2, comparison_label_2, "#FF9500")
    if not benchmark_nav.empty:
        bench_pct = _nav_to_pct(benchmark_nav.tolist())
        series_data.append({"label": "上证指数", "color": "#007AFF", "data": bench_pct, "final": _final_str(bench_pct)})

    nav_html = _render("multi_nav_card.html", {
        "issue_num": issue_num,
        "card_title": f"净值曲线 · 2022–2024 三段验证",
        "card_subtitle": nav_chart_subtitle or "万五手续费 · T+1 买入",
        "series_json": _json.dumps(series_data),
        "labels_json": _json.dumps(labels_list),
        "year_breaks_json": nav_year_breaks,
    })

    # ── Card 6: 指标有效性分析 ────────────────────────────────────────────
    metrics_rows = [
        {
            "name": "年化收益",
            "threshold": ">0% 通过",
            "cells": [{"text": f"{_ann(r)*100:+.1f}%", "status": "good" if _ann(r) > 0 else "bad"} for r in results],
        },
        {
            "name": "历史上涨比例",
            "threshold": ">50% 通过",
            "cells": [{"text": f"{_wr(r)*100:.0f}%", "status": "good" if _wr(r) > 0.5 else "bad"} for r in results],
        },
        {
            "name": "最大回撤",
            "threshold": "<30% 通过",
            "cells": [{"text": f"{_dd(r)*100:.1f}%", "status": "good" if _dd(r) < 0.3 else "bad"} for r in results],
        },
        {
            "name": "夏普比率",
            "threshold": ">0 为正",
            "cells": [{"text": f"{_sh(r):.2f}", "status": "good" if _sh(r) > 0 else "bad"} for r in results],
        },
    ]
    metrics_html = _render("metrics_card.html", {
        "issue_num": issue_num,
        "card_title": metrics_title,
        "year_headers": year_labels,
        "metrics": metrics_rows,
        "benchmark_note": benchmark_note,
    })

    # ── Card 7: Findings ────────────────────────────────────────────────────
    insight_html = _render("insight_card.html", {
        "issue_num": issue_num,
        "signal_type": signal_type,
        "strategy_name": strategy_name,
        "passed": passed,
        "insight_title": insight_title or strategy_name,
        "summary": summary,
        "findings": findings or [],
    })

    # ── Card 8: 免责声明 ────────────────────────────────────────────────────
    disclaimer_html = generate_disclaimer_card(
        upcoming_1_name=upcoming_1_name, upcoming_1_teaser=upcoming_1_teaser, upcoming_1_emoji=upcoming_1_emoji,
        upcoming_2_name=upcoming_2_name, upcoming_2_teaser=upcoming_2_teaser, upcoming_2_emoji=upcoming_2_emoji,
    )

    cards = [cover_html, entry_html, exit_html, combo_html, nav_html, metrics_html, insight_html, disclaimer_html]
    card_labels = [
        "封面 · 第①张", "买入条件 · 第②张", "卖出条件 · 第③张",
        "因子对比 · 第④张", "净值曲线 · 第⑤张", "指标分析 · 第⑥张",
        "Findings · 第⑦张", "免责声明 · 第⑧张",
    ]

    html_out = _combine_cards(cards, card_labels)
    out.write_text(html_out, encoding="utf-8")
    if auto_open:
        webbrowser.open(str(out.resolve()))
    return str(out)


def _extract_body(html: str) -> str:
    """提取 <body>…</body> 之间的内容（含直接子级）。"""
    import re
    m = re.search(r"<body[^>]*>(.*?)</body>", html, re.DOTALL | re.IGNORECASE)
    return m.group(1).strip() if m else html


def _extract_styles(html: str) -> str:
    """提取 <head> 中所有 <style>…</style> 块。"""
    import re
    blocks = re.findall(r"<style[^>]*>(.*?)</style>", html, re.DOTALL | re.IGNORECASE)
    return "\n".join(blocks)


def _scope_css(css: str, scope: str) -> str:
    """给 CSS 的每条规则加 scope 前缀，避免多张卡片合并时类名冲突。

    跳过 @规则（@keyframes、@font-face 等）和空行。
    对 * 和 body 选择器特殊处理：替换为 scope 本身。
    """
    import re
    result = []
    # 按 } 分割，保留每个规则块
    # 用简单的逐行方式处理；对嵌套 @media 不做支持（卡片CSS无嵌套规则）
    rule_re = re.compile(r'([^{]+)\{([^}]*)\}', re.DOTALL)
    last_end = 0
    for m in rule_re.finditer(css):
        selector = m.group(1).strip()
        body = m.group(2)
        # 跳过 @规则
        if selector.startswith('@'):
            result.append(m.group(0))
            continue
        # * 和 body 替换为 scope（避免覆盖全局 body 样式）
        scoped_selectors = []
        for sel in selector.split(','):
            sel = sel.strip()
            if sel in ('*', 'body'):
                scoped_selectors.append(f'{scope}')
            else:
                scoped_selectors.append(f'{scope} {sel}')
        result.append(f"{', '.join(scoped_selectors)} {{{body}}}")
        last_end = m.end()
    return '\n'.join(result)


def _combine_cards(htmls: list[str], labels: list[str] | None = None) -> str:
    """将多张独立 HTML 卡片合并为一个可纵向滚动的页面（深色背景，带编号标签）。"""
    bodies  = [_extract_body(h) for h in htmls]
    raw_css = [_extract_styles(h) for h in htmls]
    # 标签按顺序：卡片数量可变（3张旧模式 or 5/6张新模式）
    n = len(htmls)
    if labels is not None:
        pass  # 调用方自定义标签
    elif n == 6:
        labels = [
            "封面 · 第①张",
            "扫盲卡 · 第②张",
            "持仓对比 · 第③张",
            "分类对比 · 第④张",
            "结论卡 · 第⑤张",
            "免责声明 · 第⑥张",
        ]
    elif n == 5:
        labels = [
            "封面 · 第①张",
            "扫盲卡 · 第②张",
            "数据卡 · 第③张",
            "结论卡 · 第④张",
            "免责声明 · 第⑤张",
        ]
    elif n == 4:
        labels = ["封面 · 第①张", "扫盲卡 · 第②张", "数据卡 · 第③张", "结论卡 · 第④张"]
    else:
        labels = ["封面 · 截图发第一张", "数据卡 · 截图发第二张", "结论卡 · 截图发第三张"]

    # 每张卡片的CSS加命名空间，防止类名互相污染
    scoped_styles = "\n".join(
        _scope_css(css, f".cs{i}") for i, css in enumerate(raw_css)
    )

    sections_html = []
    for i, body in enumerate(bodies):
        num  = i + 1
        hint = labels[i] if i < len(labels) else f"第{num}张"
        sections_html.append(f"""
<div class="page-label">
  <div class="page-num">{num}</div>
  <div class="page-hint-text">{hint}</div>
</div>
<div class="card-section cs{i}">{body}</div>""")

    sections = "\n".join(sections_html)
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&display=swap" rel="stylesheet">
<title>社媒策略体检卡</title>
<style>
{scoped_styles}
</style>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    font-family: "SF Pro Display", "Inter", -apple-system, BlinkMacSystemFont,
                 "PingFang SC", "Noto Sans SC", "Microsoft YaHei", sans-serif;
    -webkit-font-smoothing: antialiased;
    background: #E8E8ED;
    display: flex;
    flex-direction: column;
    align-items: center;
    padding: 48px 24px;
    gap: 20px;
  }}
  .page-label {{
    width: 390px;
    display: flex;
    align-items: center;
    gap: 10px;
  }}
  .page-num {{
    width: 22px; height: 22px;
    background: #FF6500; border-radius: 50%;
    display: flex; align-items: center; justify-content: center;
    font-size: 11px; font-weight: 700; color: #fff;
    flex-shrink: 0;
  }}
  .page-hint-text {{ font-size: 11px; font-weight: 500; color: #8E8E93; }}
  .card-section {{
    box-shadow:
      0 2px 8px rgba(0,0,0,0.04),
      0 8px 24px rgba(0,0,0,0.08),
      0 24px 56px rgba(0,0,0,0.10);
    border-radius: 0;
    margin-bottom: 28px;
  }}
</style>
</head>
<body>
{sections}
</body>
</html>"""
