"""报告数据汇总。从BacktestResult计算完整专业指标集。"""
from backtest import BacktestResult
from analytics.metrics import (
    sharpe_ratio, sortino_ratio, calmar_ratio, max_drawdown,
    max_dd_duration, profit_factor, win_loss_ratio, expectancy, tail_ratio,
)


def build_tearsheet(result: BacktestResult, rf: float = 0.02) -> dict:
    nav = result.daily_nav
    returns = nav.pct_change().dropna()
    trades = result.trades
    mdd = max_drawdown(nav)
    ann_ret = result.metrics.get("annual_return", 0.0)

    return {
        "annual_return": ann_ret,
        "trade_count": len(trades),
        "win_rate": len([t for t in trades if t.pnl_ratio > 0]) / max(len(trades), 1),
        "sharpe_ratio": sharpe_ratio(returns, rf),
        "sortino_ratio": sortino_ratio(returns, rf),
        "calmar_ratio": calmar_ratio(ann_ret, mdd),
        "max_drawdown": mdd,
        "max_dd_duration": max_dd_duration(nav),
        "profit_factor": profit_factor(trades),
        "win_loss_ratio": win_loss_ratio(trades),
        "expectancy": expectancy(trades),
        "tail_ratio": tail_ratio(returns),
    }
