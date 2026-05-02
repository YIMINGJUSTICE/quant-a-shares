from analytics.rolling import auto_window_months, run_rolling, summarize


def test_backward_compat_import():
    from backtest.rolling_backtest import auto_window_months as old
    from analytics.rolling import auto_window_months as new
    assert old is new
