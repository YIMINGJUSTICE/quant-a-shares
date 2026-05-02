from analytics.path_analysis import compute


def test_backward_compat_import():
    from backtest.path_analysis import compute as old
    from analytics.path_analysis import compute as new
    assert old is new
