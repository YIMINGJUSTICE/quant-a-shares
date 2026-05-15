"""MACD 背离信号 data-stage 预计算.

向 daily_bars 注入:
  _is_pivot_low_confirmed   bool, 在 t+RIGHT 那天置 True
  _is_pivot_high_confirmed  bool, 同上
  _prev_pivot_low_close     上一个已确认 pivot_low 的 close (本日可见的)
  _prev_pivot_low_dif       上一个已确认 pivot_low 的 DIF
  _prev_pivot_high_close    上一个已确认 pivot_high 的 close
  _prev_pivot_high_dif      上一个已确认 pivot_high 的 DIF
  _is_bullish_divergence    bool, 三条件 AND
  _is_bearish_divergence    bool, 三条件 AND

参数:
  LEFT = RIGHT = 5    严格 fractal pivot
  DIF_MIN_SEP = 0.05  绝对值阈值

依赖列: code, date, close, _dif
"""
from __future__ import annotations

import numpy as np
import pandas as pd

LEFT = 5
RIGHT = 5
DIF_MIN_SEP = 0.05

# 显式声明新增 8 列的 dtype, 避免子串匹配脆弱约定
FLOAT_COLS = {
    "_prev_pivot_low_close", "_prev_pivot_low_dif",
    "_prev_pivot_high_close", "_prev_pivot_high_dif",
}
BOOL_COLS = {
    "_is_pivot_low_confirmed", "_is_pivot_high_confirmed",
    "_is_bullish_divergence", "_is_bearish_divergence",
}


def enrich_macd_divergence(daily_bars: pd.DataFrame) -> pd.DataFrame:
    """按股票 groupby 计算 pivot + divergence 标识列.

    Returns: daily_bars 副本,新增 8 列.
    """
    required_cols = {"code", "date", "close", "_dif"}
    missing = required_cols - set(daily_bars.columns)
    if missing:
        raise ValueError(f"enrich_macd_divergence: 缺少列 {missing}")

    # 空 DataFrame: 直接返回带 8 个新列的空副本, 避免 pd.concat 空列表炸
    if len(daily_bars) == 0:
        out = daily_bars.copy()
        for col in FLOAT_COLS:
            out[col] = pd.Series([], dtype=float)
        for col in BOOL_COLS:
            out[col] = pd.Series([], dtype=bool)
        return out

    out_frames = []
    for code, g in daily_bars.sort_values(["code", "date"]).groupby("code"):
        out_frames.append(_enrich_single(g.reset_index(drop=True)))
    return pd.concat(out_frames, ignore_index=True)


def _enrich_single(g: pd.DataFrame) -> pd.DataFrame:
    n = len(g)
    close = g["close"].to_numpy(dtype=float)
    dif = g["_dif"].to_numpy(dtype=float)

    # Step 1: 在中心点 t 上扫描严格 fractal pivot (LEFT 左 + RIGHT 右)
    is_pivot_low_raw = np.zeros(n, dtype=bool)
    is_pivot_high_raw = np.zeros(n, dtype=bool)

    for t in range(LEFT, n - RIGHT):
        window = close[t - LEFT : t + RIGHT + 1]
        # 严格唯一: 窗口内最小值且只出现一次, 排除平台型低点
        if close[t] == window.min() and (window == close[t]).sum() == 1:
            is_pivot_low_raw[t] = True
        if close[t] == window.max() and (window == close[t]).sum() == 1:
            is_pivot_high_raw[t] = True

    # Step 2: 确认延迟 - pivot 在 t+RIGHT 那天才被确认, 避免 lookahead bias
    is_pivot_low_confirmed = np.zeros(n, dtype=bool)
    is_pivot_high_confirmed = np.zeros(n, dtype=bool)
    if n > RIGHT:
        is_pivot_low_confirmed[RIGHT:] = is_pivot_low_raw[:-RIGHT]
        is_pivot_high_confirmed[RIGHT:] = is_pivot_high_raw[:-RIGHT]

    # Step 3: 记录到本日为止"上一个已确认 pivot"的 close/dif (本日可见, 严格用 t 之前的信息)
    prev_low_close = np.full(n, np.nan)
    prev_low_dif = np.full(n, np.nan)
    prev_high_close = np.full(n, np.nan)
    prev_high_dif = np.full(n, np.nan)

    last_low_close = last_low_dif = np.nan
    last_high_close = last_high_dif = np.nan
    for t in range(n):
        # prev 列存的是"在 t 这天能看到的、上一个确认 pivot 的值"
        # 即 t 当天若也确认新 pivot, 它本身不算 prev, 是 cur
        prev_low_close[t] = last_low_close
        prev_low_dif[t] = last_low_dif
        prev_high_close[t] = last_high_close
        prev_high_dif[t] = last_high_dif
        if is_pivot_low_confirmed[t]:
            pivot_t = t - RIGHT
            last_low_close = close[pivot_t]
            last_low_dif = dif[pivot_t]
        if is_pivot_high_confirmed[t]:
            pivot_t = t - RIGHT
            last_high_close = close[pivot_t]
            last_high_dif = dif[pivot_t]

    # Step 4: 三条件 AND 计算 bullish/bearish divergence
    is_bullish = np.zeros(n, dtype=bool)
    is_bearish = np.zeros(n, dtype=bool)
    for t in range(n):
        if is_pivot_low_confirmed[t]:
            pivot_t = t - RIGHT
            cur_close = close[pivot_t]
            cur_dif = dif[pivot_t]
            # 底背离: 价格新低 + DIF 抬升超阈值
            if (
                not np.isnan(prev_low_close[t])
                and not np.isnan(prev_low_dif[t])
                and cur_close < prev_low_close[t]
                and (cur_dif - prev_low_dif[t]) > DIF_MIN_SEP
            ):
                is_bullish[t] = True
        if is_pivot_high_confirmed[t]:
            pivot_t = t - RIGHT
            cur_close = close[pivot_t]
            cur_dif = dif[pivot_t]
            # 顶背离: 价格新高 + DIF 下降超阈值
            if (
                not np.isnan(prev_high_close[t])
                and not np.isnan(prev_high_dif[t])
                and cur_close > prev_high_close[t]
                and (prev_high_dif[t] - cur_dif) > DIF_MIN_SEP
            ):
                is_bearish[t] = True

    out = g.copy()
    out["_is_pivot_low_confirmed"] = is_pivot_low_confirmed
    out["_is_pivot_high_confirmed"] = is_pivot_high_confirmed
    out["_prev_pivot_low_close"] = prev_low_close
    out["_prev_pivot_low_dif"] = prev_low_dif
    out["_prev_pivot_high_close"] = prev_high_close
    out["_prev_pivot_high_dif"] = prev_high_dif
    out["_is_bullish_divergence"] = is_bullish
    out["_is_bearish_divergence"] = is_bearish
    return out
