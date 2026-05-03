"""数字/百分比/金额格式化工具。"""


def fmt_pct(value: float, decimals: int = 1) -> str:
    """格式化为百分比字符串。0.1234 -> '12.3%'。"""
    return f"{value * 100:.{decimals}f}%"


def fmt_ratio(value: float, decimals: int = 2) -> str:
    """格式化为比率。1.45 -> '1.45'。"""
    return f"{value:.{decimals}f}"


def fmt_money(value: float) -> str:
    """格式化为人民币金额。12345.6 -> '¥12,345.60'。"""
    return f"¥{value:,.2f}"


def fmt_int(value: int) -> str:
    """格式化为整数带千位逗号。1234 -> '1,234'。"""
    return f"{value:,d}"
