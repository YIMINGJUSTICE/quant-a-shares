"""formatter格式化工具测试。"""
from content.shared.formatter import fmt_pct, fmt_ratio, fmt_money, fmt_int


def test_fmt_pct():
    assert fmt_pct(0.1234) == "12.3%"
    assert fmt_pct(-0.05) == "-5.0%"
    assert fmt_pct(0.1234, decimals=2) == "12.34%"


def test_fmt_ratio():
    assert fmt_ratio(1.45) == "1.45"
    assert fmt_ratio(0.0, decimals=1) == "0.0"


def test_fmt_money():
    assert fmt_money(12345.6) == "¥12,345.60"


def test_fmt_int():
    assert fmt_int(1234) == "1,234"
