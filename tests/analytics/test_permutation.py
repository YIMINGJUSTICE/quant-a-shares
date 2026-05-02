from analytics.permutation import run


def test_backward_compat_import():
    from backtest.permutation_test import run as old
    from analytics.permutation import run as new
    assert old is new
