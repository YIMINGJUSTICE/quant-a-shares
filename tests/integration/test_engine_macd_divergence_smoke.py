"""ep14 集成 smoke: 合成数据跑 BacktestEngine,验证 enrich+signal+exit 全链路。

目标:
- enrich 函数注入的 _is_bullish_divergence / _is_bearish_divergence 列被 signal/exit 正确读取
- 底背离触发 entry → engine T+1 开盘买入
- 顶背离 OR 30 日兜底触发 exit → engine T+1 开盘卖出
- 入场 timing 不越过 pivot 确认日(无 lookahead bias)

合成 70 个非周五日期,1 只股票,价格走势含:
- pivot_low_1 at i=11 (close=90, DIF=-1.0)
- pivot_low_2 at i=27 (close=85 < 90, DIF=-0.5,抬升 0.5 满足阈值) → 底背离
- pivot_high_1 at i=44 (close=120, DIF=+1.5)
- pivot_high_2 at i=58 (close=124 > 120, DIF=+0.9,下降 0.6 满足阈值) → 顶背离
"""
from datetime import date, timedelta
from typing import List

import pandas as pd

from backtest.engine import BacktestEngine
from pipeline.enrich_macd_divergence import enrich_macd_divergence
from signals import SignalResult
from signals.exit.fixed_hold import FixedHoldExit
from signals.exit.signal_driven import SignalDrivenExit
from signals.macd_divergence_signal import MACDDivergenceSignal


def _gen_no_friday_dates(base: date, n: int) -> List[date]:
    """生成 n 个连续日期,跳过所有周五(MACDDivergenceSignal 在周五跳过开仓)."""
    dates: List[date] = []
    d = base
    while len(dates) < n:
        if d.weekday() != 4:
            dates.append(d)
        d += timedelta(days=1)
    return dates


def _build_synthetic_bars() -> pd.DataFrame:
    """合成 70 个交易日,单股 000A,含 2 组 pivot_low + 2 组 pivot_high."""
    close = [
        # 0-5 filler
        100, 100, 100, 100, 100, 100,
        # 6-16: pivot_low_1 at i=11 (close=90)
        101, 100,  99,  98,  97,  90,  95,  96,  97,  98,  99,
        # 17-21 transition
        100, 100, 100, 100, 100,
        # 22-32: pivot_low_2 at i=27 (close=85 < 90 = price 新低)
        101, 100,  99,  98,  97,  85,  90,  92,  94,  96,  98,
        # 33-38 rebound
        100, 105, 110, 113, 115, 117,
        # 39-49: pivot_high_1 at i=44 (close=120)
        108, 110, 112, 115, 118, 120, 118, 116, 114, 112, 110,
        # 50-52 transition
        112, 114, 115,
        # 53-63: pivot_high_2 at i=58 (close=124 > 120 = price 新高)
        115, 118, 120, 122, 123, 124, 123, 122, 121, 120, 118,
        # 64-69 trailing
        115, 113, 110, 108, 105, 102,
    ]
    assert len(close) == 70, f"unexpected length {len(close)}"

    dif = [0.0] * 70
    dif[11] = -1.0   # pivot_low_1 DIF
    dif[27] = -0.5   # pivot_low_2 DIF: 抬升 0.5 满足 > 0.05 阈值 → 底背离
    dif[44] =  1.5   # pivot_high_1 DIF
    dif[58] =  0.9   # pivot_high_2 DIF: 下降 0.6 满足 > 0.05 阈值 → 顶背离

    dates = _gen_no_friday_dates(date(2024, 1, 1), 70)
    rows = []
    for i, c in enumerate(close):
        rows.append({
            "code": "000A",
            "date": dates[i].strftime("%Y-%m-%d"),
            "open": c,
            "high": c + 1,
            "low":  c - 1,
            "close": c,
            "amount": 5e6,   # 配合 turn=0.05 → market_cap_b = 5e6 * 100 / 0.05 / 1e8 = 100 亿
            "turn": 0.05,
            "tradestatus": "1",
            "isST": "0",
            "pctChg": 1.0,
            "_dif": dif[i],
        })
    return pd.DataFrame(rows)


def test_engine_smoke_with_divergence_entry_and_exit():
    """完整链路: enrich → signal_fn → engine entry → exit."""
    bars_raw = _build_synthetic_bars()
    bars = enrich_macd_divergence(bars_raw)

    # ── 验证 enrich 阶段产生 ≥ 1 底背离 + ≥ 1 顶背离 ─────────────────
    bull_count = int(bars["_is_bullish_divergence"].sum())
    bear_count = int(bars["_is_bearish_divergence"].sum())
    assert bull_count >= 1, f"合成数据应至少 1 个底背离,实际 {bull_count}"
    assert bear_count >= 1, f"合成数据应至少 1 个顶背离,实际 {bear_count}"

    # ── 构造 engine wiring ─────────────────────────────────────────
    trading_days = sorted([
        date.fromisoformat(d) for d in bars["date"].unique()
    ])
    start_date = trading_days[0]
    end_date = trading_days[-1]

    sig = MACDDivergenceSignal()
    def signal_fn(d: date) -> List[SignalResult]:
        return sig.compute(d, bars)

    def prev_close_fn(code: str, d: date) -> float:
        date_str = d.strftime("%Y-%m-%d")
        rows = bars[(bars["code"] == code) & (bars["date"] < date_str)].sort_values("date")
        return float(rows.iloc[-1]["close"]) if len(rows) else 0.0

    def next_day_open_fn(code: str, d: date) -> float:
        date_str = d.strftime("%Y-%m-%d")
        rows = bars[(bars["code"] == code) & (bars["date"] == date_str)]
        return float(rows.iloc[0]["open"]) if len(rows) else prev_close_fn(code, d)

    def daily_bar_fn(code: str, d: date) -> pd.Series:
        # ExitSignal 通过 today_row 读 _is_bearish_divergence,必须把它带过来
        date_str = d.strftime("%Y-%m-%d")
        rows = bars[(bars["code"] == code) & (bars["date"] == date_str)]
        if rows.empty:
            return pd.Series(dtype=float)
        r = rows.iloc[0]
        return pd.Series({
            "open":  float(r["open"]),
            "high":  float(r["high"]),
            "low":   float(r["low"]),
            "close": float(r["close"]),
            "is_limit_down": False,
            "_is_bearish_divergence": bool(r["_is_bearish_divergence"]),
        })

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
        exits=[
            SignalDrivenExit(check="bearish_divergence"),
            FixedHoldExit(hold_days=30),
        ],
    )

    # ── 验证至少 1 入场 + 1 出场 ──────────────────────────────────
    assert len(result.trades) >= 1, f"应至少 1 笔 trade,实际 {len(result.trades)}"
    trade = result.trades[0]
    assert trade.sell_date is not None, "trade 必须有 sell_date(已出场)"
    assert trade.exit_reason in ("bearish_divergence", "fixed_hold_30d"), (
        f"unexpected exit_reason: {trade.exit_reason!r}"
    )

    # ── 验证 timing 无 lookahead: entry 日 >= 第一个 bullish confirm + 1 ─
    bull_idx = bars.index[bars["_is_bullish_divergence"]].tolist()
    first_bull_date = date.fromisoformat(bars.loc[bull_idx[0], "date"])
    assert trade.buy_date > first_bull_date, (
        f"entry {trade.buy_date} 应严格晚于 confirm 日 {first_bull_date} "
        f"(T+1 入场,无 lookahead)"
    )
