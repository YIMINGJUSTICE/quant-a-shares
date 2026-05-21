"""临时脚本：导出 KDJ 和 MACD 的 Walk-Forward 每窗口详细数据，供 W04 文章使用。"""
from __future__ import annotations
import sys, time
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import pandas as pd
from data.bao_fetcher import BaoFetcher
from backtest.rolling_backtest import run_rolling, auto_window_months
from backtest.engine import BacktestEngine
from signals.exit.fixed_hold import FixedHoldExit
from run.strategy_registry import get_strategy

BUFFER_START = "2021-11-01"
OVERALL_START = "2022-01-01"
OVERALL_END = "2024-12-31"


def load_common(fetcher, max_stocks=None):
    trading_days = fetcher.get_trading_calendar(BUFFER_START, OVERALL_END)
    universe_df = fetcher.get_stock_universe_df(exclude_star=True)
    ipo_ok = universe_df["ipoDate"] <= OVERALL_END
    out_ok = (
        (universe_df["outDate"] == "") |
        (universe_df["outDate"] == "0000-00-00") |
        (universe_df["outDate"] >= OVERALL_START)
    )
    all_codes = universe_df.loc[ipo_ok & out_ok, "code"].tolist()
    all_codes = [c for c in all_codes if not c.startswith("sz.3")]
    if max_stocks:
        all_codes = all_codes[:max_stocks]
    print(f"  股票池：{len(all_codes)} 只")

    daily_bars = fetcher.get_daily_bars(all_codes, BUFFER_START, OVERALL_END)
    daily_bars = daily_bars.sort_values(["code", "date"]).reset_index(drop=True)
    return trading_days, universe_df, daily_bars, all_codes


def build_bars_by_date(daily_bars):
    bars_by_date = {}
    for d, grp in daily_bars.groupby("date"):
        bars_by_date[str(d)] = grp.set_index("code")
    return bars_by_date


def precompute_macd(daily_bars):
    grp = daily_bars.groupby("code")
    _ema12 = grp["close"].transform(lambda s: s.ewm(span=12, adjust=False).mean())
    _ema26 = grp["close"].transform(lambda s: s.ewm(span=26, adjust=False).mean())
    daily_bars["_dif"] = _ema12 - _ema26
    daily_bars["_dea"] = (
        daily_bars.groupby("code")["_dif"]
        .transform(lambda s: s.ewm(span=9, adjust=False).mean())
    )
    daily_bars["_dif_prev"] = daily_bars.groupby("code")["_dif"].transform(lambda s: s.shift(1))
    daily_bars["_dea_prev"] = daily_bars.groupby("code")["_dea"].transform(lambda s: s.shift(1))
    return daily_bars


def precompute_kdj(daily_bars):
    grp = daily_bars.groupby("code")
    _low9 = grp["low"].transform(lambda s: s.rolling(9, min_periods=9).min())
    _high9 = grp["high"].transform(lambda s: s.rolling(9, min_periods=9).max())
    _denom = (_high9 - _low9).replace(0, float('nan'))
    _rsv = (daily_bars["close"] - _low9) / _denom * 100

    def _kdj_smooth(rsv_series):
        k_vals, d_vals = [], []
        k_prev, d_prev = 50.0, 50.0
        for val in rsv_series:
            if pd.isna(val):
                k_vals.append(float('nan'))
                d_vals.append(float('nan'))
            else:
                k = 2/3 * k_prev + 1/3 * val
                d = 2/3 * d_prev + 1/3 * k
                k_vals.append(k)
                d_vals.append(d)
                k_prev, d_prev = k, d
        return pd.Series(k_vals, index=rsv_series.index), pd.Series(d_vals, index=rsv_series.index)

    _kdj_results = daily_bars.groupby("code").apply(
        lambda g: pd.DataFrame(dict(zip(["_kdj_k", "_kdj_d"], _kdj_smooth(
            _rsv.loc[g.index]
        ))), index=g.index)
    )
    if hasattr(_kdj_results, 'droplevel'):
        _kdj_results = _kdj_results.droplevel(0)
    daily_bars["_kdj_k"] = _kdj_results["_kdj_k"]
    daily_bars["_kdj_d"] = _kdj_results["_kdj_d"]
    daily_bars["_kdj_k_prev"] = daily_bars.groupby("code")["_kdj_k"].transform(lambda s: s.shift(1))
    daily_bars["_kdj_d_prev"] = daily_bars.groupby("code")["_kdj_d"].transform(lambda s: s.shift(1))
    return daily_bars


def macd_signal_fn(daily_bars, universe_df):
    from signals import SignalResult
    cap_min, cap_max = 50, 500

    def _fn(d: date) -> list[SignalResult]:
        d_str = str(d)
        day_df = daily_bars[daily_bars["date"] == d_str].copy()
        if day_df.empty:
            return []
        day_df["_cap"] = day_df.apply(
            lambda r: r["amount"] * 100 / r["turn"] / 1e8 if r["turn"] > 0 else 0, axis=1
        )
        mask = (
            (day_df["_dif_prev"] < day_df["_dea_prev"]) &
            (day_df["_dif"] > day_df["_dea"]) &
            (day_df["_cap"] >= cap_min) & (day_df["_cap"] <= cap_max)
        )
        codes = day_df[mask]["code"].tolist()
        return [SignalResult(code=c, signal_type="macd", score=1.0, query_date=d) for c in codes]
    return _fn


def kdj_signal_fn(daily_bars, universe_df):
    from signals import SignalResult
    cap_min, cap_max = 50, 500
    K_OVERSOLD = 20

    def _fn(d: date) -> list[SignalResult]:
        d_str = str(d)
        day_df = daily_bars[daily_bars["date"] == d_str].copy()
        if day_df.empty:
            return []
        day_df["_cap"] = day_df.apply(
            lambda r: r["amount"] * 100 / r["turn"] / 1e8 if r["turn"] > 0 else 0, axis=1
        )
        mask = (
            (day_df["_kdj_k_prev"] < day_df["_kdj_d_prev"]) &
            (day_df["_kdj_k"] > day_df["_kdj_d"]) &
            (day_df["_kdj_k"] < K_OVERSOLD) &
            (day_df["_cap"] >= cap_min) & (day_df["_cap"] <= cap_max)
        )
        codes = day_df[mask]["code"].tolist()
        return [SignalResult(code=c, signal_type="kdj", score=1.0, query_date=d) for c in codes]
    return _fn


def run_wf(name, signal_fn, trading_days, bars_by_date,
           window_months=6, step_months=3):
    print(f"\n{'='*60}")
    print(f"  Walk-Forward: {name}")
    print('='*60)
    w_months, s_months = window_months, step_months
    print(f"  窗口={w_months}个月，步长={s_months}个月")
    results = run_rolling(
        signal_fn, trading_days, bars_by_date,
        window_months=w_months, step_months=s_months,
        hold_days=5,
    )
    print(f"\n{'─'*60}")
    print(f"{'窗口':<10} {'开始':<12} {'结束':<12} {'胜率':>6} {'年化':>8} {'笔数':>6} {'结果':>5}")
    print('─'*60)
    for r in results:
        status = "✓通过" if r.passed else "✗"
        print(f"{r.label:<10} {str(r.start):<12} {str(r.end):<12} "
              f"{r.win_rate:>5.1%} {r.annual_return:>+7.1%} {r.trade_count:>6} {status:>5}")
    passed = sum(1 for r in results if r.passed)
    print(f"{'─'*60}")
    print(f"  通过率：{passed}/{len(results)} = {passed/len(results):.0%}")
    return results


def main():
    fetcher = BaoFetcher(cache_dir="data/cache")
    print("[数据] 加载中（使用缓存）...")
    trading_days, universe_df, daily_bars, all_codes = load_common(fetcher)

    # MACD
    print("\n[预计算] MACD 指标...")
    macd_bars = daily_bars.copy()
    macd_bars = precompute_macd(macd_bars)
    macd_bars_by_date = build_bars_by_date(macd_bars)
    macd_fn = macd_signal_fn(macd_bars, universe_df)
    run_wf("MACD 金叉", macd_fn, trading_days, macd_bars_by_date,
           window_months=6, step_months=3)

    # KDJ
    print("\n[预计算] KDJ 指标...")
    kdj_bars = daily_bars.copy()
    kdj_bars = precompute_kdj(kdj_bars)
    kdj_bars_by_date = build_bars_by_date(kdj_bars)
    kdj_fn = kdj_signal_fn(kdj_bars, universe_df)
    run_wf("KDJ 超卖金叉", kdj_fn, trading_days, kdj_bars_by_date,
           window_months=6, step_months=3)


if __name__ == "__main__":
    main()
