# tests/signals/test_intraday_filter.py
import datetime as dt
from datetime import date
from typing import List

import pandas as pd
import pytest

from tests.signals.conftest import (
    make_min1_bars,
    make_min5_bars,
)
from signals.intraday_filter import IntradayFilter

QUERY_DATE = date(2024, 3, 15)
CODE = "000001.XSHE"


class TestHelpers:
    def test_make_min1_bars_row_count(self):
        """当日225根 + 历史5日各225根 = 1350行"""
        df = make_min1_bars(CODE, QUERY_DATE)
        assert len(df) == 225 * 6

    def test_make_min1_bars_columns(self):
        df = make_min1_bars(CODE, QUERY_DATE)
        for col in ("code", "open", "high", "low", "close", "volume", "money"):
            assert col in df.columns

    def test_make_min1_bars_zero_hist(self):
        """n_hist_days=0 时只有当日225行"""
        df = make_min1_bars(CODE, QUERY_DATE, n_hist_days=0)
        assert len(df) == 225

    def test_make_min5_bars_row_count(self):
        """45根5分钟bar"""
        df = make_min5_bars(CODE, QUERY_DATE)
        assert len(df) == 45

    def test_make_min5_bars_day_low_injected(self):
        """day_low 注入到索引0 bar的low"""
        df = make_min5_bars(CODE, QUERY_DATE, day_low=95.0)
        assert df.iloc[0]["low"] == 95.0
        assert df["low"].min() == 95.0

    def test_min5_index_36_is_1400(self):
        """5分钟bar索引36对应14:00，索引44对应14:40"""
        df = make_min5_bars(CODE, QUERY_DATE)
        assert df.index[36].time() == dt.time(14, 0)
        assert df.index[44].time() == dt.time(14, 40)


class TestCheckVolumeVwap:
    """A 组：分时量价三个条件（A1/A2/A3）单元测试"""

    def _build(
        self,
        today_morning_vol=500,
        today_afternoon_vol=300,
        hist_morning_vol=1000,
        hist_afternoon_vol=600,
        uniform_price=100.0,
        close_1444=None,
        n_hist_days=5,
    ):
        df = make_min1_bars(
            CODE, QUERY_DATE,
            n_hist_days=n_hist_days,
            today_morning_vol=today_morning_vol,
            today_afternoon_vol=today_afternoon_vol,
            hist_morning_vol=hist_morning_vol,
            hist_afternoon_vol=hist_afternoon_vol,
            uniform_price=uniform_price,
            close_1444=close_1444,
        )
        day_start = pd.Timestamp(QUERY_DATE)
        day_end = day_start + pd.Timedelta(days=1)
        code_bars = df[df["code"] == CODE]
        m1_today = code_bars[(code_bars.index >= day_start) & (code_bars.index < day_end)]
        m1_hist = code_bars[code_bars.index < day_start]
        vwap = m1_today["money"].sum() / m1_today["volume"].sum()
        current_price = float(m1_today[m1_today.index.time == dt.time(14, 44)].iloc[-1]["close"])
        return IntradayFilter(), m1_today, m1_hist, vwap, current_price

    def test_a1_fails_morning_vol_exceeds_threshold(self):
        """A1: 今日上午量 >= 均量×1.1 → False"""
        f, today, hist, vwap, cp = self._build(today_morning_vol=1200, hist_morning_vol=1000)
        assert f._check_volume_vwap(today, hist, vwap, cp) is False

    def test_a1_boundary(self):
        """A1: 今日上午量 >= 均量×1.1 → False；严格小于 → True
        注意：conftest 按 vol/180 分配再累加，存在浮点误差，故用 1200（>>1100）
        代替精确 1100 来测试"超过阈值"分支，避免 FP 边界不稳定。
        """
        # 明显超过 1000×1.1=1100 → 条件失败（>= 1.1 触发过滤）
        f, today, hist, vwap, cp = self._build(
            today_morning_vol=1200,
            today_afternoon_vol=300,
            hist_morning_vol=1000,
            hist_afternoon_vol=600,
            close_1444=100.5,
        )
        assert f._check_volume_vwap(today, hist, vwap, cp) is False

        # 严格小于 1100 → A1 通过
        f2, today2, hist2, vwap2, cp2 = self._build(
            today_morning_vol=1099,
            today_afternoon_vol=300,
            hist_morning_vol=1000,
            hist_afternoon_vol=600,
            close_1444=100.5,
        )
        assert f2._check_volume_vwap(today2, hist2, vwap2, cp2) is True

    def test_a2_fails_afternoon_vol_not_shrinking(self):
        """A2: 今日午后量 >= 均量×0.8 → False"""
        f, today, hist, vwap, cp = self._build(
            today_morning_vol=500, today_afternoon_vol=600, hist_afternoon_vol=600,
        )
        assert f._check_volume_vwap(today, hist, vwap, cp) is False

    def test_a3_fails_price_below_vwap_threshold(self):
        """A3: current_price < VWAP×0.995 → False"""
        f, today, hist, vwap, cp = self._build(
            today_morning_vol=500, today_afternoon_vol=300, close_1444=99.4,
        )
        assert f._check_volume_vwap(today, hist, vwap, cp) is False

    def test_a3_passes_price_above_vwap(self):
        """A3: current_price >= VWAP×0.995 → A3 通过"""
        f, today, hist, vwap, cp = self._build(
            today_morning_vol=500, today_afternoon_vol=300, close_1444=100.5,
        )
        assert f._check_volume_vwap(today, hist, vwap, cp) is True

    def test_a1_a2_pass_when_no_history(self):
        """历史数据0天: A1/A2 均视为满足"""
        f, today, hist, vwap, cp = self._build(
            today_morning_vol=9999, today_afternoon_vol=9999, n_hist_days=0, close_1444=100.5,
        )
        assert f._check_volume_vwap(today, hist, vwap, cp) is True


class TestCheckPattern:
    """B 组：盘中形态四个条件（B1/B2/B3/B4）单元测试"""

    VWAP = 100.0
    PREV_CLOSE = 99.0
    OPEN_PRICE = 99.5
    CURRENT_PRICE = 101.0  # 对应 closes[44]=101.0

    def _make_passing_closes(self) -> List[float]:
        """
        构造 B 组全部满足的 closes（45个值）。
        - 索引37（14:05）close=101.0，周边100.0 → MA5=100.2，101.0>100.2 → B2 阳线通过
        - 索引42/43/44 递增（无连跌）→ B3 通过
        - day_low 由测试传入（98.0），(101.0-98)/98≈3.1% > 0.3% → B1 通过
        """
        closes = [100.0] * 45
        closes[37] = 101.0  # 14:05 bar 的 close 明确高于 MA5
        closes[42] = 100.3
        closes[43] = 100.5
        closes[44] = 101.0  # current_price = CURRENT_PRICE
        return closes

    def _make_passing_opens(self, closes: List[float]) -> List[float]:
        """对应的 opens：索引37 设为 99.0（阳线：open < close=101.0）"""
        opens = list(closes)
        opens[37] = 99.0
        return opens

    def test_b1_fails_rebound_insufficient(self):
        """B1: 从最低点反弹 ≤ 0.3% → False"""
        # current_price=101.0，强制所有bar的low=100.9 → 反弹=(101.0-100.9)/100.9≈0.1%
        # 注意：此处绕过 make_min5_bars 手动构造 DataFrame，原因是需要所有 bar 的 low 均为 100.9
        # （make_min5_bars 的 day_low 参数只注入 bar[0]，其他 bar 的 low 会被 close*0.995 覆盖）
        closes = self._make_passing_closes()
        opens = self._make_passing_opens(closes)
        ts_list = [
            pd.Timestamp(dt.datetime.combine(QUERY_DATE, dt.time(9, 30)) + dt.timedelta(minutes=5 * i))
            if i < 24 else
            pd.Timestamp(dt.datetime.combine(QUERY_DATE, dt.time(13, 0)) + dt.timedelta(minutes=5 * (i - 24)))
            for i in range(45)
        ]
        rows = []
        for i, ts in enumerate(ts_list):
            c = closes[i]
            o = opens[i]
            rows.append({
                "code": CODE,
                "open": o, "high": c * 1.005, "low": 100.9,  # 强制 low=100.9
                "close": c, "volume": 10_000, "money": 10_000 * c,
            })
        df = pd.DataFrame(rows, index=pd.DatetimeIndex(ts_list))
        f = IntradayFilter()
        assert f._check_pattern(df, self.VWAP, self.PREV_CLOSE, self.OPEN_PRICE, self.CURRENT_PRICE) is False

    def test_b2_fails_no_bullish_above_ma(self):
        """B2: 14:00后无阳线（所有bar close=open）→ False"""
        closes = [100.0] * 45
        # 全部平盘（close==open），B2 无阳线
        df = make_min5_bars(CODE, QUERY_DATE, closes=closes, day_low=98.0)
        f = IntradayFilter()
        # B1: (101.0-98)/98≈3.1%>0.3% 通过；B2 失败
        assert f._check_pattern(df, self.VWAP, self.PREV_CLOSE, self.OPEN_PRICE, self.CURRENT_PRICE) is False

    def test_b2_passes_with_fewer_than_5_bars_for_ma(self):
        """B2/B3 边界：可用bar < 5 for MA，< 3 for B3 时均视为满足

        - 构造只有2根bar：14:00(close=101.0,open=99.0) 和 14:05(close=102.0,open=100.5)
        - 14:05 bar_pos=1：MA=mean([101.0,102.0])=101.5，102.0>101.5 → B2 通过
        - B3: 2根<3 → 视为满足；B4: 102.0>prev_close=99.0 → 通过
        """
        ts1 = pd.Timestamp(dt.datetime.combine(QUERY_DATE, dt.time(14, 0)))
        ts2 = pd.Timestamp(dt.datetime.combine(QUERY_DATE, dt.time(14, 5)))
        short_df = pd.DataFrame([
            {"code": CODE, "open": 99.0, "high": 102.0, "low": 98.0, "close": 101.0,
             "volume": 1000, "money": 101_000.0},
            {"code": CODE, "open": 100.5, "high": 103.0, "low": 100.0, "close": 102.0,
             "volume": 1000, "money": 102_000.0},
        ], index=pd.DatetimeIndex([ts1, ts2]))
        f = IntradayFilter()
        result = f._check_pattern(short_df, self.VWAP, self.PREV_CLOSE, self.OPEN_PRICE, 102.0)
        assert result is True  # MA用实际2根均值，结果正确，不崩溃

    def test_b3_fails_consecutive_decline(self):
        """B3: 近3根有两连跌 → False"""
        closes = self._make_passing_closes()
        opens = self._make_passing_opens(closes)
        # 最后3根强制下跌：100.5 → 100.2 → 99.8
        closes[42] = 100.5
        closes[43] = 100.2
        closes[44] = 99.8   # current_price 对应此值
        df = make_min5_bars(CODE, QUERY_DATE, closes=closes, opens=opens, day_low=98.0)
        f = IntradayFilter()
        # B1: (99.8-98)/98≈1.8%>0.3% 通过；B2: 索引37阳线(close=101.0>MA=100.2) 通过；B3 失败
        assert f._check_pattern(df, self.VWAP, self.PREV_CLOSE, self.OPEN_PRICE, 99.8) is False

    def test_b4_fails_price_below_all_supports(self):
        """B4: current_price 低于 prev_close、VWAP 和 open_price 全部三个 → False"""
        closes = self._make_passing_closes()
        opens = self._make_passing_opens(closes)
        df = make_min5_bars(CODE, QUERY_DATE, closes=closes, opens=opens, day_low=95.0)
        f = IntradayFilter()
        # current_price=97.0 < prev_close=99.0，< vwap=100.0，< open_price=99.5 → B4 失败
        # B1: (97.0-95.0)/95.0≈2.1%>0.3% 通过；B2: 索引37阳线通过；B3通过
        assert f._check_pattern(df, vwap=100.0, prev_close_price=99.0, open_price=99.5, current_price=97.0) is False

    def test_b_all_pass(self):
        """B 组全部满足 → True"""
        closes = self._make_passing_closes()
        opens = self._make_passing_opens(closes)
        df = make_min5_bars(CODE, QUERY_DATE, closes=closes, opens=opens, day_low=98.0)
        f = IntradayFilter()
        # B1: (101.0-98)/98≈3.1%>0.3% ✓
        # B2: 索引37 close=101.0>open=99.0（阳线），MA5=100.2，101.0>100.2 ✓
        # B3: closes[42..44]=[100.3,100.5,101.0]，无连跌 ✓
        # B4: 101.0>prev_close=99.0 ✓
        assert f._check_pattern(df, self.VWAP, self.PREV_CLOSE, self.OPEN_PRICE, self.CURRENT_PRICE) is True


class TestApply:
    """apply() 端到端批量过滤全流程测试"""

    def _build_passing_inputs(self, code: str = CODE):
        """构造 apply() 的全部输入，使该 code 通过所有条件。"""
        min1 = make_min1_bars(
            code, QUERY_DATE,
            today_morning_vol=500,       # < 1000×1.1=1100 → A1 通过
            today_afternoon_vol=300,     # < 600×0.8=480 → A2 通过
            hist_morning_vol=1000,
            hist_afternoon_vol=600,
            close_1444=101.0,            # > 100×0.995=99.5 → A3 通过
            open_price=99.5,
        )
        # B 组满足的5分钟K线
        closes = [100.0] * 45
        closes[37] = 101.0   # 14:05 阳线（MA5=100.2，101.0>100.2）
        closes[42] = 100.3
        closes[43] = 100.5
        closes[44] = 101.0
        opens = list(closes)
        opens[37] = 99.0     # 14:05 阳线
        min5 = make_min5_bars(code, QUERY_DATE, closes=closes, opens=opens, day_low=98.0)
        prev_close = pd.Series({code: 99.0})
        return min1, min5, prev_close

    def test_all_conditions_pass_single_code(self):
        """全部条件满足（单股票）→ 返回 [code]"""
        min1, min5, prev_close = self._build_passing_inputs()
        result = IntradayFilter().apply([CODE], QUERY_DATE, min1, min5, prev_close)
        assert result == [CODE]

    def test_a_fail_returns_empty(self):
        """A 组失败（上午放量）→ 返回 []"""
        min1 = make_min1_bars(
            CODE, QUERY_DATE,
            today_morning_vol=1200,  # >= 1000×1.1 → A1 失败
        )
        closes = [100.0] * 45
        min5 = make_min5_bars(CODE, QUERY_DATE, closes=closes)
        prev_close = pd.Series({CODE: 99.0})
        result = IntradayFilter().apply([CODE], QUERY_DATE, min1, min5, prev_close)
        assert result == []

    def test_multi_code_preserves_order(self):
        """多股票：部分通过，顺序与输入 codes 一致"""
        code_a = "000001.XSHE"
        code_b = "000002.XSHE"  # 将会失败（A1 放量）
        code_c = "000003.XSHE"

        min1_a, min5_a, _ = self._build_passing_inputs(code_a)
        min1_c, min5_c, _ = self._build_passing_inputs(code_c)

        # code_b: A1 放量 → 失败
        min1_b = make_min1_bars(code_b, QUERY_DATE, today_morning_vol=1200)
        closes_b = [100.0] * 45
        min5_b = make_min5_bars(code_b, QUERY_DATE, closes=closes_b)

        min1 = pd.concat([min1_a, min1_b, min1_c])
        min5 = pd.concat([min5_a, min5_b, min5_c])
        prev_close = pd.Series({code_a: 99.0, code_b: 99.0, code_c: 99.0})

        result = IntradayFilter().apply([code_a, code_b, code_c], QUERY_DATE, min1, min5, prev_close)
        assert result == [code_a, code_c]

    def test_zero_hist_does_not_filter_on_volume(self):
        """历史数据0天 → 量能条件视为满足，不因此被过滤"""
        min1 = make_min1_bars(
            CODE, QUERY_DATE,
            n_hist_days=0,
            today_morning_vol=9999,   # 若有均量必失败
            today_afternoon_vol=9999,
            close_1444=101.0,         # A3 通过
            open_price=99.5,
        )
        closes = [100.0] * 45
        closes[37] = 101.0
        opens = list(closes)
        opens[37] = 99.0
        min5 = make_min5_bars(CODE, QUERY_DATE, closes=closes, opens=opens, day_low=98.0)
        prev_close = pd.Series({CODE: 99.0})
        result = IntradayFilter().apply([CODE], QUERY_DATE, min1, min5, prev_close)
        assert result == [CODE]


@pytest.mark.integration
class TestIntradayFilterIntegration:
    """
    集成测试：使用聚宽 API 拉取真实分钟数据，端到端验证。
    运行：pytest -m integration tests/signals/test_intraday_filter.py
    """

    def test_real_data_does_not_crash(self):
        """真实分钟数据端到端验证：apply() 不崩溃，返回值格式正确。

        选取平安银行(000001.XSHE)和贵州茅台(600519.XSHG)作为代表性样本。
        日期固定为 2025-03-14（已知有数据的交易日）。
        prev_close 使用近似收盘价（测试不验证具体结果，只验证不崩溃和类型正确）。
        """
        try:
            import jqdatasdk as jq
            from data.config_loader import load_config
            cfg = load_config()
            jq.auth(cfg["jqdata"]["username"], cfg["jqdata"]["password"])
        except Exception as e:
            pytest.skip(f"聚宽 API 不可用或配置缺失: {e}")

        test_date = date(2025, 3, 14)
        test_codes = ["000001.XSHE", "600519.XSHG"]

        # 拉取当日+前5日共6个交易日的1分钟数据
        trading_days = jq.get_trade_days(
            start_date=test_date - pd.Timedelta(days=10),
            end_date=test_date,
        )[-6:]

        dfs1 = []
        for code in test_codes:
            for d in trading_days:
                df = jq.get_price(
                    code,
                    start_date=str(d) + " 09:30:00",
                    end_date=str(d) + " 14:45:00",
                    frequency="1m",
                    fields=["open", "high", "low", "close", "volume", "money"],
                )
                df["code"] = code
                dfs1.append(df)
        min1_bars = pd.concat(dfs1)
        if min1_bars.empty:
            pytest.skip("1分钟数据为空")

        dfs5 = []
        for code in test_codes:
            df5 = jq.get_price(
                code,
                start_date=str(test_date) + " 09:30:00",
                end_date=str(test_date) + " 14:45:00",
                frequency="5m",
                fields=["open", "high", "low", "close", "volume", "money"],
            )
            df5["code"] = code
            dfs5.append(df5)
        min5_bars = pd.concat(dfs5)
        if min5_bars.empty:
            pytest.skip("5分钟数据为空")

        prev_close = pd.Series({"000001.XSHE": 11.5, "600519.XSHG": 1500.0})

        f = IntradayFilter()
        result = f.apply(test_codes, test_date, min1_bars, min5_bars, prev_close)

        assert isinstance(result, list)
        for code in result:
            assert isinstance(code, str)
            assert code in test_codes
