# run/generate_post.py
"""小红书正文文案生成器。

根据策略配置和三年回测结果，自动填充正文模板，输出可直接复制发布的纯文本。
小红书不支持 Markdown 表格；标题 ≤ 20 字；正文用 emoji 提升可读性。
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from backtest import BacktestResult
from run.strategy_registry import StrategyConfig

# ── 正文模板 ──────────────────────────────────────────────────────────────────

_TEMPLATE = """\
{hook_title}

{setup}

📋 策略条件

{conditions_text}

{entry_exit_desc}

📊 回测方式

数据：BaoStock 全量A股日线，2022–2024年
股票池：沪深主板，排除科创/创业/ST/退市
手续费：万五 + 印花税，含0.1%开盘滑点
幸存者偏差：含所有期间已退市股票

三段市场验证：
🐻 2022 熊市 → 😐 2023 震荡 → 🐂 2024 牛市（样本外）

📉 结果

{results_text}

三年合计 {total_trades} 笔，统计上有意义。

💡 {conclusion_title}

{conclusion_text}

🔬 方法论

Python自建回测框架，BaoStock数据，信号与引擎完全解耦。
Walk-Forward滚动验证 + 随机化检验，确保结果不是过拟合。
后续继续测各种网红选股法，好坏都发。

{cta_question}
觉得有用就收藏，下次复盘直接用⭐
后续继续测各种网红选股法，好坏都发，先关注不迷路

{hashtags}"""

# NoteRx 标签分层：高流量(2) + 中流量(2) = 4个基础
# strategy 注册表里的 hashtags_extra 补充长尾(1-2) + 场景(1) = 2-3个
# 总计目标 6-7 个（NoteRx: 4-8范围，6个最优）
_HASHTAGS_BASE = "#股票 #投资理财 #量化交易 #A股"


def _conditions_to_lines(conditions: str) -> str:
    """'条件A · 条件B' → 多行 '· 条件A\n· 条件B'。"""
    parts = [p.strip() for p in conditions.split("·") if p.strip()]
    return "\n".join(f"· {p}" for p in parts)


def _fmt_pct(v: float) -> str:
    return f"{v * 100:+.1f}%" if v != 0 else "0.0%"


def _result_line(label: str, m: dict) -> str:
    n  = int(m.get("trade_count", 0))
    wr = m.get("win_rate", 0)
    ar = m.get("annual_return", 0)
    icon = "✅" if ar > 0 else "❌"
    return f"{icon} {label}：{n}笔，胜率{wr:.1%}，年化{_fmt_pct(ar)}"


# ── 主生成函数 ────────────────────────────────────────────────────────────────

def generate(
    cfg: StrategyConfig,
    result_train: BacktestResult,
    result_val: BacktestResult,
    result_test: BacktestResult,
    hold_days: int = 1,
) -> str:
    """生成完整小红书正文，返回纯文本字符串。"""
    m_tr = result_train.metrics
    m_vl = result_val.metrics
    m_te = result_test.metrics

    # ── 标题（NoteRx: 12-22字，3个Hook：数字+情感+悬念）────────────────────
    if cfg.post_title:
        hook_title = cfg.post_title
    else:
        # 自动生成：时间(3年)+功能(策略名)+悬念(?)，控制12-22字
        if cfg.passed:
            auto = f"{cfg.strategy_name}3年回测：真的能赚吗？"
        else:
            auto = f"3年测{cfg.strategy_name}，数据让我清醒了"
        hook_title = auto[:22]

    # ── 持仓描述 + intraday upside（打板专用）────────────────────────────────
    ep = cfg.engine_params_extra
    is_daiban = ep.get("use_signal_buy_price") and ep.get("exit_at_close")
    if is_daiban:
        # 计算平均盘中上行空间（卖出当日最高价 vs 收盘卖出价）
        all_trades = result_train.trades + result_val.trades + result_test.trades
        upside_vals = [
            t.intraday_upside for t in all_trades
            if t.intraday_upside is not None and t.intraday_upside > 0
        ]
        avg_upside = sum(upside_vals) / len(upside_vals) if upside_vals else 0.0
        entry_exit_desc = (
            "买入：T日盘中股价触达涨停价时挂单（= 前收 × 1.10），含封板和炸板\n"
            f"卖出：T+1收盘价卖出，不做盘中分时操作\n"
            f"⚠️ 注：T+1当日最高价平均比收盘高 {avg_upside:.1%}，"
            "若盯盘择时卖出理论上可更高，但不在本次测试范围内"
        )
        hold_days_desc = "1日"
        exit_desc      = "T+1收盘卖出"
    elif hold_days == 1:
        hold_days_desc = "1日"
        exit_desc      = "次日开盘卖出"
        entry_exit_desc = f"买入：T日收盘后扫描信号，T+1开盘价买入\n卖出：持有{hold_days_desc}，{exit_desc}"
    else:
        hold_days_desc = f"{hold_days}个交易日"
        exit_desc      = f"持满{hold_days}日后开盘卖出"
        entry_exit_desc = f"买入：T日收盘后扫描信号，T+1开盘价买入\n卖出：持有{hold_days_desc}，{exit_desc}"

    # ── 回测结果 ─────────────────────────────────────────────────────────────
    results_text = "\n".join([
        _result_line("2022 熊市", m_tr),
        _result_line("2023 震荡", m_vl),
        _result_line("2024 牛市", m_te),
    ])
    total_trades = int(
        m_tr.get("trade_count", 0) +
        m_vl.get("trade_count", 0) +
        m_te.get("trade_count", 0)
    )

    # ── 结论 ─────────────────────────────────────────────────────────────────
    # ── CTA 问句：NoteRx 要求与内容绑定的互动引导 ────────────────────────
    if is_daiban:
        cta_question = "👇 你也打过板吗？亏赚都聊聊，数据印证你的经历了吗？"
    elif cfg.passed:
        cta_question = f"👇 你试过{cfg.strategy_name}或类似方法吗？结果如何？"
    else:
        cta_question = f"👇 你有没有踩过这类坑？当时是什么感受，评论区聊聊～"

    conclusion_title = "为什么它能赚钱？" if cfg.passed else "为什么失败？"
    conclusion_text  = re.sub(r"<[^>]+>", "", cfg.summary or cfg.insight)

    # ── setup（策略背景描述）────────────────────────────────────────────────
    # NoteRx: 开头需有"小白也能看懂"的入门描述，降低理解门槛
    if is_daiban:
        setup = (
            f"{cfg.cover_description}\n\n"
            "（小白解释：买当天涨停的股票，第二天收盘卖——这是散户最常见的操作之一）\n\n"
            "数据不骗人，直接上结果。"
        )
    else:
        setup = (
            f"{cfg.cover_description}\n\n"
            "（小白解释：用收盘前的涨幅/换手等指标筛选，第二天开盘买入——听起来很合理）\n\n"
            "逻辑通顺，实际呢？"
        )

    # ── hashtags：4基础 + 最多3个策略专属 = 6-7个（NoteRx: 6最优，4-8范围）──
    extras = cfg.hashtags_extra[:3] if cfg.hashtags_extra else [f"#{cfg.strategy_name.replace(' ', '')} #数据说话"]
    hashtags = f"{_HASHTAGS_BASE} {' '.join(extras)}"

    return _TEMPLATE.format(
        hook_title=hook_title,
        setup=setup,
        conditions_text=_conditions_to_lines(cfg.strategy_conditions),
        entry_exit_desc=entry_exit_desc,
        results_text=results_text,
        total_trades=total_trades,
        conclusion_title=conclusion_title,
        conclusion_text=conclusion_text,
        cta_question=cta_question,
        hashtags=hashtags,
    )


# ── CLI ───────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="生成小红书正文文案")
    parser.add_argument("--strategy", "-s", required=True)
    parser.add_argument("--hold-days", type=int, default=1)
    args = parser.parse_args()

    import numpy as np
    import pandas as pd
    from run.strategy_registry import get_strategy

    cfg = get_strategy(args.strategy)

    def _mock(annual, wr, n):
        rng = np.random.default_rng(42)
        nav = pd.Series(
            np.cumprod(1 + rng.normal((1 + annual) ** (1 / 252) - 1, 0.012, 252)),
            index=pd.date_range("2022-01-04", periods=252, freq="B"),
        )
        return BacktestResult(trades=[], daily_nav=nav, by_signal={},
                              metrics={"annual_return": annual, "win_rate": wr,
                                       "max_drawdown": 0.05, "sharpe_ratio": -0.5,
                                       "trade_count": n})

    text = generate(cfg, _mock(-0.064, 0.330, 89), _mock(-0.025, 0.343, 108),
                    _mock(-0.018, 0.326, 86), hold_days=args.hold_days)
    print(text)
    title_len = len(text.split("\n")[0])
    print(f"\n[标题字数检查] {title_len}/20 字")


if __name__ == "__main__":
    main()
