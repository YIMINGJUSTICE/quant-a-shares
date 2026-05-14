# backtest/rolling_backtest.py
"""滚动窗口回测（Walk-Forward Analysis）。

对固定规则策略（无参数优化）做多窗口稳定性验证，
检验策略在不同市场环境下的一致性，而非单纯看三年均值。

用法：
    from backtest.rolling_backtest import run_rolling, auto_window_months

    windows = run_rolling(signal_fn, trading_days, bars_by_date,
                          start="2022-01-01", end="2024-12-31",
                          window_months=6, step_months=3)
    # windows: List[WindowResult]
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import List

from dateutil.relativedelta import relativedelta

from backtest.engine import BacktestEngine
from signals.exit.fixed_hold import FixedHoldExit


# ── 数据结构 ──────────────────────────────────────────────────────────────────

@dataclass
class WindowResult:
    """单个滚动窗口的回测结果摘要。"""
    label: str          # 显示标签，如 "22Q1-Q2"
    start: date
    end: date
    win_rate: float
    annual_return: float
    max_drawdown: float
    sharpe: float
    trade_count: int
    passed: bool        # win_rate >= 0.50 且 annual_return >= 0


# ── 窗口自动计算 ──────────────────────────────────────────────────────────────

def auto_window_months(avg_trades_per_year: float) -> tuple[int, int]:
    """根据策略年均交易笔数，自动推荐 (window_months, step_months)。

    原则：单窗口内至少 40 笔交易。
    """
    trades_per_month = avg_trades_per_year / 12
    if trades_per_month < 1:
        return 12, 6    # 极低频：12个月窗口
    elif trades_per_month < 8:
        return 6, 3     # 低频（如EOD）：6个月窗口
    elif trades_per_month < 40:
        return 3, 1     # 中频（如Breakout）：3个月窗口
    else:
        return 2, 1     # 高频（如Pullback）：2个月窗口


def _generate_windows(
    start: str, end: str, window_months: int, step_months: int
) -> list[tuple[date, date]]:
    """生成 (window_start, window_end) 日期对列表。"""
    s = date.fromisoformat(start)
    e = date.fromisoformat(end)
    windows = []
    cur = s
    while True:
        win_end = cur + relativedelta(months=window_months) - relativedelta(days=1)
        if win_end > e:
            break
        windows.append((cur, win_end))
        cur += relativedelta(months=step_months)
    return windows


def _label(start: date, end: date) -> str:
    """生成简短窗口标签，如 '22H1'、'23Q1'。"""
    if (end - start).days >= 330:
        return start.strftime("%y年")
    elif (end - start).days >= 150:
        half = "H1" if start.month <= 6 else "H2"
        return f"{start.strftime('%y')}{half}"
    else:
        q = (start.month - 1) // 3 + 1
        return f"{start.strftime('%y')}Q{q}"


# ── 回测参数（与 run_strategy.py 保持一致）────────────────────────────────────

_BACKTEST_PARAMS = {
    "backtest": {
        "commission_rate": 0.0005,
        "slippage_rate":   0.001,
        "buy_cost_rate":   0.0015,   # commission + slippage
        "sell_cost_rate":  0.0025,   # commission + slippage + stamp duty 0.1%
        "initial_cash":    1_000_000,
    },
    "risk": {
        "position_sizing":  {"base_pct": 0.10, "max_positions": 10},
        "circuit_breaker":  {
            "consecutive_losses": 3,
            "weekly_loss_pct":    0.05,
            "monthly_loss_pct":   0.10,
        },
        "reduced_ratio": 0.5,
    },
}


# ── 主函数 ────────────────────────────────────────────────────────────────────

def run_rolling(
    signal_fn,
    trading_days: List[date],
    bars_by_date: dict,
    start: str = "2022-01-01",
    end: str   = "2024-12-31",
    window_months: int = 6,
    step_months:   int = 3,
    hold_days:     int = 1,
) -> list[WindowResult]:
    """在 [start, end] 范围内按滚动窗口运行回测。

    Returns:
        List[WindowResult]，按时间排序。
    """
    import pandas as pd

    windows = _generate_windows(start, end, window_months, step_months)
    results = []

    print(f"[滚动] {window_months}个月窗口 / {step_months}个月步长 → {len(windows)} 个窗口")

    for i, (w_start, w_end) in enumerate(windows):
        engine = BacktestEngine(_BACKTEST_PARAMS)

        def _next_open(code: str, d: date) -> float:
            day_df = bars_by_date.get(d.strftime("%Y-%m-%d"))
            return float(day_df.at[code, "open"]) if day_df is not None and code in day_df.index else 0.0

        def _prev_close(code: str, d: date) -> float:
            return 0.0

        def _daily_bar(code: str, d: date) -> "pd.Series":
            import pandas as _pd
            day_df = bars_by_date.get(d.strftime("%Y-%m-%d"))
            if day_df is not None and code in day_df.index:
                r = day_df.loc[code]
                return _pd.Series({
                    "open": float(r["open"]), "high": float(r["high"]),
                    "low":  float(r["low"]),  "close": float(r["close"]),
                    "is_limit_down": False,
                })
            return _pd.Series({"open": 0.0, "high": 0.0, "low": 0.0,
                                "close": 0.0, "is_limit_down": False})

        r = engine.run(
            start_date=w_start, end_date=w_end,
            trading_days=trading_days,
            signal_fn=signal_fn,
            intraday_filter_fn=None, market_regime_fn=None, data_fn=None,
            prev_close_fn=_prev_close,
            daily_bar_fn=_daily_bar,
            simple_exit_mode=True,
            next_day_open_fn=_next_open,
            exits=[FixedHoldExit(hold_days=hold_days)],
        )
        m = r.metrics
        wr = m.get("win_rate", 0)
        ar = m.get("annual_return", 0)
        n  = int(m.get("trade_count", 0))

        wr_label = f"{wr:.0%}"
        ar_label = f"{ar:+.0%}"
        ok = "✓" if wr >= 0.50 and ar >= 0 else "✗"
        print(f"  [{i+1:02d}] {w_start} ~ {w_end}  "
              f"胜率{wr_label}  年化{ar_label}  {n}笔  {ok}")

        results.append(WindowResult(
            label=_label(w_start, w_end),
            start=w_start, end=w_end,
            win_rate=wr, annual_return=ar,
            max_drawdown=m.get("max_drawdown", 0),
            sharpe=m.get("sharpe_ratio", 0),
            trade_count=n,
            passed=(wr >= 0.50 and ar >= 0),
        ))

    passed_n = sum(1 for r in results if r.passed)
    print(f"\n[滚动] 通过率：{passed_n}/{len(results)} 个窗口  "
          f"({passed_n/len(results):.0%})\n")
    return results


# ── 汇总统计 ──────────────────────────────────────────────────────────────────

def summarize(results: list[WindowResult]) -> dict:
    """计算滚动窗口汇总统计。"""
    import statistics
    wrs = [r.win_rate for r in results]
    ars = [r.annual_return for r in results]
    return {
        "n_windows":       len(results),
        "n_passed":        sum(1 for r in results if r.passed),
        "pass_rate":       sum(1 for r in results if r.passed) / len(results),
        "wr_mean":         statistics.mean(wrs),
        "wr_std":          statistics.stdev(wrs) if len(wrs) > 1 else 0,
        "wr_min":          min(wrs),
        "wr_max":          max(wrs),
        "ar_mean":         statistics.mean(ars),
        "ar_std":          statistics.stdev(ars) if len(ars) > 1 else 0,
        "ar_positive_pct": sum(1 for a in ars if a > 0) / len(ars),
    }
