# backtest/engine.py
from __future__ import annotations

from datetime import date
from typing import Callable, Dict, List, Optional, Tuple

import pandas as pd

from backtest import BacktestResult, TradeRecord
from backtest.exit_tracker import ExitTracker
from backtest.metrics import MetricsCalculator
from backtest.portfolio import PortfolioState
from risk import Portfolio, Position, RiskState, SizedOrder
from risk.circuit import CircuitBreaker
from risk.position import PositionSizer
from signals import SignalResult
from signals.exit.base import ExitSignal
from signals.exit.fixed_hold import FixedHoldExit


class BacktestEngine:
    """
    回测主引擎：逐日驱动，调用 M1-M4 模块，产出 BacktestResult。

    每日循环步骤：
    1. 处理昨日 limit_down_pending 持仓（以当日开盘价出场）
    2. 递增所有 active 持仓的 hold_days
    3. 获取当日信号，通过盘面过滤
    4. 加载分钟数据，运行 ExitTracker 处理持仓
    5. 通过 M4 计算仓位，执行开仓
    6. 记录当日净值
    """

    def __init__(self, params: dict) -> None:
        self._params = params
        self._buy_cost = params["backtest"]["buy_cost_rate"]
        self._sell_cost = params["backtest"]["sell_cost_rate"]
        self._initial_cash = params["backtest"].get("initial_cash", 1_000_000)

    def run(
        self,
        start_date: date,
        end_date: date,
        trading_days: List[date],
        signal_fn: Callable[[date], List[SignalResult]],
        intraday_filter_fn: Optional[Callable[[List[str], date], List[str]]],
        market_regime_fn: Optional[Callable[[date], str]],
        data_fn: Optional[Callable[[str, date], Tuple[pd.DataFrame, pd.DataFrame]]],
        prev_close_fn: Callable[[str, date], float],
        daily_bar_fn: Callable[[str, date], pd.Series],
        simple_exit_mode: bool = False,
        next_day_open_fn: Optional[Callable[[str, date], float]] = None,
        exits: Optional[List[ExitSignal]] = None,
        entry_basis: str = "next_open",
    ) -> BacktestResult:
        """
        逐日驱动回测。

        signal_fn(date) → List[SignalResult]：当日日线信号（已过 M3a）
        intraday_filter_fn(codes, date) → List[str]：M3b 盘面过滤
        market_regime_fn(date) → str："NORMAL"/"REDUCED"/"PAUSED"
        data_fn(code, date) → (min1_bars, min5_bars)：按需加载当日分钟数据
        prev_close_fn(code, date) → float：昨日收盘价（用于开仓 raw price）
        daily_bar_fn(code, date) → pd.Series：当日日线 bar（含 open, is_limit_down）
        """
        portfolio = PortfolioState(self._initial_cash)
        exit_tracker = ExitTracker()
        circuit_breaker = CircuitBreaker()
        position_sizer = PositionSizer()

        risk_state = RiskState()
        trades: List[TradeRecord] = []
        daily_nav_dict: Dict[date, float] = {}

        if simple_exit_mode:
            assert next_day_open_fn is not None, "next_day_open_fn required when simple_exit_mode=True"

        days_in_range = [d for d in trading_days if start_date <= d <= end_date]
        # 信号驱动型出场（KDJ/MACD/止损）在当日检测 → 次日开盘执行，消除 look-ahead bias
        _next_day_map: dict = {}
        for _i, _d in enumerate(days_in_range):
            if _i + 1 < len(days_in_range):
                _next_day_map[_d] = days_in_range[_i + 1]
        prev_date: Optional[date] = None
        # T+1 买入：信号日 T 的信号推迟到 T+1 开盘执行
        pending_signals: List[SignalResult] = []

        for trading_day in days_in_range:
            # ── 步骤1：处理昨日跌停挂单 ──────────────────────────────────
            for code in list(portfolio.positions.keys()):
                pos = portfolio.positions[code]
                if pos.status == "limit_down_pending":
                    daily_bar = daily_bar_fn(code, trading_day)
                    open_price = float(daily_bar["open"])
                    record = portfolio.close_position(
                        code, open_price, self._sell_cost, trading_day, "limit_down_exit"
                    )
                    trades.append(record)
                    risk_state = self._update_risk_state(risk_state, record)

            # ── 步骤2：递增 active 持仓 hold_days ────────────────────────
            for code in list(portfolio.positions.keys()):
                if portfolio.positions[code].status == "active":
                    portfolio.increment_hold_days(code)

            # ── 步骤3：执行上一交易日的待买信号（T+1 开盘买入）─────────────
            if simple_exit_mode and pending_signals:
                for sig in pending_signals:
                    if sig.code in portfolio.positions:
                        continue
                    if portfolio.cash <= 0:
                        break
                    open_price = next_day_open_fn(sig.code, trading_day)
                    if open_price <= 0:
                        continue
                    # 每笔建仓前重新按当前现金定仓，避免多信号日现金透支
                    size_yuan = portfolio.cash * 0.10
                    order = SizedOrder(
                        code=sig.code,
                        signal_type=sig.signal_type,
                        score=sig.score,
                        size_yuan=size_yuan,
                    )
                    try:
                        portfolio.open_position(order, open_price, self._buy_cost, trading_day)
                    except ValueError:
                        pass
                pending_signals = []

            # ── 步骤4（旧步骤3）：获取当日信号 ────────────────────────────
            if simple_exit_mode:
                passing_signals = [
                    s for s in signal_fn(trading_day)
                    if s.code not in portfolio.positions
                ]
            else:
                assert market_regime_fn is not None, "market_regime_fn required when simple_exit_mode=False"
                assert intraday_filter_fn is not None, "intraday_filter_fn required when simple_exit_mode=False"
                assert data_fn is not None, "data_fn required when simple_exit_mode=False"
                regime = market_regime_fn(trading_day)
                passing_signals: List[SignalResult] = []
                if regime != "PAUSED":
                    all_signals = signal_fn(trading_day)
                    if all_signals:
                        signal_codes = [s.code for s in all_signals]
                        passing_codes = intraday_filter_fn(signal_codes, trading_day)
                        passing_set = set(passing_codes)
                        passing_signals = [
                            s for s in all_signals
                            if s.code in passing_set and s.code not in portfolio.positions
                        ]

            # ── 步骤4：出场逻辑 ────────────────────────────────────────────────
            closing_prices: Dict[str, float] = {}
            today_closed_trades: List[TradeRecord] = []

            if simple_exit_mode:
                # 默认兜底：未传 exits 时等同旧 exit_hold_days=1 行为
                active_exits = exits if exits else [FixedHoldExit(hold_days=1)]

                for code in list(portfolio.positions.keys()):
                    pos = portfolio.positions.get(code)
                    if pos is None:
                        continue

                    # daily_bar_fn 失败时用空 Series 兜底，让 ExitSignal 自己决定
                    # （FixedHoldExit 不读 today_row 仍能 force-close，
                    #   SignalDrivenExit NaN-safe 返回 False。这是关键的旧引擎行为兼容性：
                    #   旧引擎 exit 分支不调 daily_bar_fn 直接 force-close，
                    #   missing-bar 不能阻止 hold_days 兜底出场）
                    try:
                        today_row = daily_bar_fn(code, trading_day)
                    except Exception:
                        today_row = pd.Series(dtype=float)

                    # 更新持有期最高价（含买入当日）：trailing 型出场（ATRExit）依赖 peak_price。
                    # simple_exit_mode 此前从不维护 peak_price（恒=建仓价），导致 ATR 跟踪止损
                    # 退化为「建仓价-Nx ATR」固定止损。用当日 high，T 日已知，无 look-ahead。
                    _high = today_row.get("high")
                    if pd.notna(_high) and float(_high) > pos.peak_price:
                        pos.peak_price = float(_high)

                    # A股 T+1：当日买入不能当日卖出（peak 已更新，仅跳过出场判断）
                    if pos.hold_days == 0:
                        continue

                    # 按列表顺序问每个 ExitSignal，先到者胜
                    decision = None
                    for exit_signal in active_exits:
                        result = exit_signal.should_exit(pos, today_row)
                        if result.should_exit:
                            decision = result
                            break

                    if decision is not None:
                        # 按 price_basis 路由价格
                        if decision.price_basis == "next_open":
                            # 信号驱动型出场：当日收盘检测 → 次日开盘执行（消除 look-ahead）
                            # 若为最后一个交易日无次日，降级到今日收盘价
                            next_day = _next_day_map.get(trading_day)
                            if next_day is not None:
                                exit_price = next_day_open_fn(code, next_day)
                            else:
                                exit_price = float(today_row.get("close", 0.0)) or next_day_open_fn(code, trading_day)
                        elif decision.price_basis == "today_open":
                            # FixedHoldExit：计数触发，不依赖收盘数据，当日开盘执行正确
                            exit_price = next_day_open_fn(code, trading_day)
                        elif decision.price_basis == "next_close":
                            # 次日收盘卖出
                            next_day = _next_day_map.get(trading_day)
                            if next_day is not None:
                                try:
                                    next_bar = daily_bar_fn(code, next_day)
                                    exit_price = float(next_bar["close"])
                                except (KeyError, TypeError):
                                    exit_price = float(today_row.get("close", 0.0)) or next_day_open_fn(code, trading_day)
                            else:
                                exit_price = float(today_row.get("close", 0.0)) or next_day_open_fn(code, trading_day)
                        elif decision.price_basis == "today_close":
                            try:
                                exit_price = float(today_row["close"])
                            except (KeyError, TypeError) as e:
                                raise ValueError(
                                    f"price_basis='today_close' 但 today_row['close'] "
                                    f"不可用 (code={code} date={trading_day}): {e}. "
                                    f"daily_bar_fn 失败时不应使用 today_close basis."
                                ) from e
                        elif decision.price_basis == "today_high":
                            try:
                                exit_price = float(today_row["high"])
                            except (KeyError, TypeError) as e:
                                raise ValueError(
                                    f"price_basis='today_high' 但 today_row['high'] "
                                    f"不可用 (code={code} date={trading_day}): {e}."
                                ) from e
                        else:
                            raise ValueError(
                                f"unknown price_basis: {decision.price_basis!r}"
                            )

                        record = portfolio.close_position(
                            code, exit_price, self._sell_cost,
                            trading_day, decision.reason,
                        )
                        trades.append(record)
                        today_closed_trades.append(record)
                        risk_state = self._update_risk_state(risk_state, record)
                    else:
                        # 未离场，记当日收盘价用于 NAV 估值
                        # 数据缺失日 NAV 用 buy_price 兜底（罕见 — BaoStock 数据正常时
                        # 不会发生；持续 bar miss 会让 NAV 在缺失期间虚假平直线，
                        # 退市/停牌等场景需要单独处理。当前为 known limitation。）
                        try:
                            closing_prices[code] = float(today_row["close"])
                        except (KeyError, TypeError):
                            closing_prices[code] = portfolio.positions[code].buy_price

                # 日末回填机会成本字段
                for record in today_closed_trades:
                    try:
                        bar = daily_bar_fn(record.code, record.sell_date)
                        record.sell_day_open = record.sell_price
                        record.sell_day_high = float(bar["high"])
                        record.intraday_upside = (record.sell_day_high - record.sell_price) / record.sell_price
                    except Exception as e:
                        import warnings
                        warnings.warn(f"机会成本字段回填失败 code={record.code} date={record.sell_date}: {e}")

            else:
                # ── 原有 ExitTracker 逻辑（保持不变）────────────────────────
                for code in list(portfolio.positions.keys()):
                    pos = portfolio.positions.get(code)
                    if pos is None or pos.status != "active":
                        continue
                    try:
                        min1, min5 = data_fn(code, trading_day)
                        daily_bar = daily_bar_fn(code, trading_day)
                        is_ld = bool(daily_bar.get("is_limit_down", False))
                    except Exception:
                        continue

                    exit_event, new_peak, new_trailing = exit_tracker.simulate_day(
                        pos, min1, min5, self._params, is_limit_down=is_ld
                    )

                    if exit_event is not None:
                        record = portfolio.close_position(
                            code, exit_event.exit_price, self._sell_cost,
                            trading_day, exit_event.exit_reason
                        )
                        trades.append(record)
                        risk_state = self._update_risk_state(risk_state, record)
                    else:
                        new_status = "limit_down_pending" if is_ld else "active"
                        portfolio.update_position_state(code, new_peak, new_trailing, new_status)
                        if not min1.empty:
                            closing_prices[code] = float(min1.iloc[-1]["close"])

            # ── 步骤5：开仓（simple_exit_mode 存入待执行队列，T+1 再买）────
            if passing_signals:
                if simple_exit_mode:
                    if entry_basis == "today_close":
                        # 尾盘买进：信号当日以收盘价立即建仓（hold_days=0，T+1 才能卖出）
                        for sig in passing_signals:
                            if sig.code in portfolio.positions:
                                continue
                            if portfolio.cash <= 0:
                                break
                            try:
                                sig_bar = daily_bar_fn(sig.code, trading_day)
                                close_price = float(sig_bar["close"])
                                if close_price <= 0:
                                    continue
                            except Exception:
                                continue
                            size_yuan = portfolio.cash * 0.10
                            order = SizedOrder(
                                code=sig.code,
                                signal_type=sig.signal_type,
                                score=sig.score,
                                size_yuan=size_yuan,
                            )
                            try:
                                portfolio.open_position(order, close_price, self._buy_cost, trading_day)
                            except ValueError:
                                pass
                    else:
                        # 默认：信号存入队列，下一交易日开盘执行（T+1 买入）
                        pending_signals = passing_signals
                else:
                    m4_portfolio = self._to_m4_portfolio(portfolio, closing_prices)
                    allowed, risk_ratio, _ = circuit_breaker.check(risk_state)
                    orders = position_sizer.compute(
                        passing_signals, m4_portfolio, regime, allowed, risk_ratio
                    )
                    for order in orders:
                        if order.code in portfolio.positions:
                            continue
                        raw_price = prev_close_fn(order.code, trading_day)
                        try:
                            portfolio.open_position(order, raw_price, self._buy_cost, trading_day)
                        except ValueError:
                            pass  # 仓位太小，跳过

            # ── 步骤6：记录净值 ───────────────────────────────────────────
            for code, pos in portfolio.positions.items():
                if code not in closing_prices:
                    closing_prices[code] = pos.buy_price
            daily_nav_dict[trading_day] = portfolio.nav(closing_prices)

            # 周/月边界重置 risk_state
            risk_state = self._reset_risk_state_if_needed(risk_state, trading_day, prev_date)
            prev_date = trading_day

        # ── 生成 BacktestResult ───────────────────────────────────────────
        if daily_nav_dict:
            nav_series = pd.Series(daily_nav_dict) / self._initial_cash
        else:
            nav_series = pd.Series(dtype=float)

        calc = MetricsCalculator()
        metrics, by_signal = calc.compute(trades, nav_series)
        return BacktestResult(trades=trades, daily_nav=nav_series, metrics=metrics, by_signal=by_signal)

    # ── 内部辅助方法 ───────────────────────────────────────────────────────

    def _update_risk_state(self, state: RiskState, record: TradeRecord) -> RiskState:
        """更新连续亏损计数和周/月累计盈亏。保本计入亏损。"""
        new_consecutive = state.consecutive_losses + 1 if record.pnl_ratio <= 0 else 0
        return RiskState(
            weekly_pnl_ratio=state.weekly_pnl_ratio + record.pnl_ratio,
            monthly_pnl_ratio=state.monthly_pnl_ratio + record.pnl_ratio,
            consecutive_losses=new_consecutive,
        )

    def _reset_risk_state_if_needed(
        self, state: RiskState, today: date, prev_date: Optional[date]
    ) -> RiskState:
        """在周/月边界重置累计盈亏。"""
        if prev_date is None:
            return state
        new_weekly = 0.0 if today.weekday() == 0 else state.weekly_pnl_ratio
        new_monthly = 0.0 if today.month != prev_date.month else state.monthly_pnl_ratio
        return RiskState(
            weekly_pnl_ratio=new_weekly,
            monthly_pnl_ratio=new_monthly,
            consecutive_losses=state.consecutive_losses,
        )

    def _to_m4_portfolio(
        self, portfolio: PortfolioState, current_prices: Dict[str, float]
    ) -> Portfolio:
        """将 PortfolioState 转换为 M4 的 Portfolio 快照。"""
        positions = [
            Position(
                code=pos.code,
                cost_price=pos.buy_price,
                current_price=current_prices.get(pos.code, pos.buy_price),
                quantity=pos.shares,
                days_held=pos.hold_days,
                signal_type=pos.signal_type,
            )
            for pos in portfolio.positions.values()
        ]
        return Portfolio(
            net_value=portfolio.nav(current_prices),
            positions=positions,
        )
