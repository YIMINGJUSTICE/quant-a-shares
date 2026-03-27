# run/smoke_test.py
"""
尾盘选股策略冒烟测试（BaoStock 版本）。

用法：
    python run/smoke_test.py                    # 全量回测 2022-2024
    python run/smoke_test.py --start 2023-01-01 --end 2023-12-31
    python run/smoke_test.py --max-stocks 100   # 快速验证（抽样100只股票）
    python run/smoke_test.py --report output/report.html
"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import date, datetime
from pathlib import Path
from typing import List, Tuple

import pandas as pd

# 项目根路径加入 sys.path
sys.path.insert(0, str(Path(__file__).parent.parent))

from backtest.engine import BacktestEngine
from backtest.report import generate_html_report
from data.bao_fetcher import BaoFetcher
from signals.eod_signal import EODSignal
from signals import SignalResult


def main():
    parser = argparse.ArgumentParser(description="尾盘选股策略冒烟测试")
    parser.add_argument("--start", default="2022-01-01", help="回测开始日期 YYYY-MM-DD")
    parser.add_argument("--end", default="2024-12-31", help="回测结束日期 YYYY-MM-DD")
    parser.add_argument("--max-stocks", type=int, default=None,
                        help="限制股票数量（用于快速验证）")
    parser.add_argument("--report", default=None,
                        help="生成 HTML 报告的输出路径")
    args = parser.parse_args()

    start_date = date.fromisoformat(args.start)
    end_date = date.fromisoformat(args.end)

    print(f"[配置] 回测区间：{start_date} ~ {end_date}")
    print("[初始化] 连接 BaoStock...")

    fetcher = BaoFetcher(cache_dir="data/cache")

    # ── 1. 获取交易日历 ──────────────────────────────────────────────
    print("[数据] 获取交易日历...")
    # buffer：多拉 25 个交易日用于 MA/量比计算
    buffer_start = "2021-11-01"  # 2022-01-01 往前约 40 个交易日
    trading_days = fetcher.get_trading_calendar(buffer_start, args.end)
    backtest_days = [d for d in trading_days if start_date <= d <= end_date]
    print(f"  回测交易日：{len(backtest_days)} 天")

    # ── 2. 获取股票宇宙 ──────────────────────────────────────────────
    print("[数据] 获取A股列表...")
    all_codes = fetcher.get_all_a_shares(args.start)
    if args.max_stocks:
        all_codes = all_codes[: args.max_stocks]
        print(f"  使用 {len(all_codes)} 只股票（--max-stocks 模式）")
    else:
        print(f"  全市场：{len(all_codes)} 只股票")

    # ── 3. 拉取日线数据（含 buffer）──────────────────────────────────
    print("[数据] 拉取日线数据（含 25 日 buffer）...")
    t0 = time.time()
    daily_bars = fetcher.get_daily_bars(all_codes, buffer_start, args.end)
    print(f"  完成，耗时 {time.time() - t0:.1f}s，共 {len(daily_bars):,} 行")

    # ── 4. 构造回调函数 ──────────────────────────────────────────────
    eod_signal = EODSignal()

    def signal_fn(d: date) -> List[SignalResult]:
        return eod_signal.compute(d, daily_bars)

    def prev_close_fn(code: str, d: date) -> float:
        """取该股票最近一个有效收盘价作为买入价参考。"""
        date_str = d.strftime("%Y-%m-%d")
        rows = daily_bars[
            (daily_bars["code"] == code) & (daily_bars["date"] < date_str)
        ].sort_values("date")
        if rows.empty:
            return 0.0
        return float(rows.iloc[-1]["close"])

    def next_day_open_fn(code: str, d: date) -> float:
        """取该股票当日开盘价。"""
        date_str = d.strftime("%Y-%m-%d")
        rows = daily_bars[
            (daily_bars["code"] == code) & (daily_bars["date"] == date_str)
        ]
        if rows.empty:
            return prev_close_fn(code, d)  # 无数据时用前收
        return float(rows.iloc[0]["open"])

    def daily_bar_fn(code: str, d: date) -> pd.Series:
        """取该股票当日日线 bar。"""
        date_str = d.strftime("%Y-%m-%d")
        rows = daily_bars[
            (daily_bars["code"] == code) & (daily_bars["date"] == date_str)
        ]
        if rows.empty:
            return pd.Series({"open": 0.0, "high": 0.0, "low": 0.0, "close": 0.0,
                               "is_limit_down": False})
        r = rows.iloc[0]
        return pd.Series({
            "open": float(r["open"]),
            "high": float(r["high"]),
            "low": float(r["low"]),
            "close": float(r["close"]),
            "is_limit_down": False,
        })

    # ── 5. 运行回测 ──────────────────────────────────────────────────
    params = {
        "backtest": {
            "buy_cost_rate": 0.0003,
            "sell_cost_rate": 0.0013,
            "initial_cash": 1_000_000,
        },
        "risk": {
            "position_sizing": {"base_pct": 0.10, "max_positions": 10},
            "circuit_breaker": {
                "consecutive_losses": 3,
                "weekly_loss_pct": 0.05,
                "monthly_loss_pct": 0.10,
            },
            "reduced_ratio": 0.5,
        },
    }

    print("\n[回测] 开始运行...")
    t1 = time.time()
    engine = BacktestEngine(params)
    result = engine.run(
        start_date=start_date,
        end_date=end_date,
        trading_days=trading_days,
        signal_fn=signal_fn,
        intraday_filter_fn=None,
        market_regime_fn=None,
        data_fn=None,
        prev_close_fn=prev_close_fn,
        daily_bar_fn=daily_bar_fn,
        simple_exit_mode=True,
        next_day_open_fn=next_day_open_fn,
    )
    print(f"[回测] 完成，耗时 {time.time() - t1:.1f}s")

    # ── 6. 打印核心指标 ──────────────────────────────────────────────
    m = result.metrics
    print("\n" + "=" * 50)
    print("  核心指标")
    print("=" * 50)
    print(f"  总交易笔数：{len(result.trades)}")
    print(f"  胜率：{m.get('win_rate', 0):.1%}")
    print(f"  年化收益：{m.get('annual_return', 0):.1%}")
    print(f"  最大回撤：{m.get('max_drawdown', 0):.1%}")
    print(f"  夏普比率：{m.get('sharpe_ratio', 0):.2f}")

    # ── 7. 机会成本分析 ──────────────────────────────────────────────
    if result.trades:
        upsides = [t.intraday_upside for t in result.trades]
        market_caps = [t.market_cap_b for t in result.trades if t.market_cap_b > 0]

        print("\n  机会成本分析（卖出当日日内最高 vs 开盘价）")
        print(f"  intraday_upside 中位数：{pd.Series(upsides).median():.2%}")
        print(f"  intraday_upside 均值：{pd.Series(upsides).mean():.2%}")
        print(f"  intraday_upside > 2% 占比：{sum(u > 0.02 for u in upsides) / len(upsides):.1%}")

        if market_caps:
            caps = pd.Series(market_caps)
            print(f"\n  市值分布（亿元）")
            print(f"  中位数：{caps.median():.1f}  均值：{caps.mean():.1f}")
            print(f"  < 100亿：{(caps < 100).sum()} 笔  100-200亿：{((caps >= 100) & (caps < 200)).sum()} 笔  > 200亿：{(caps >= 200).sum()} 笔")

    # ── 8. 生成 HTML 报告 ────────────────────────────────────────────
    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        path = generate_html_report(
            result,
            output_path=args.report,
            title=f"尾盘选股策略回测 {args.start}~{args.end}",
            auto_open=True,
        )
        print(f"\n[报告] 已生成：{path}")


if __name__ == "__main__":
    main()
