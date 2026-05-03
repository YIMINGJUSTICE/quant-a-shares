"""auto_findings测试（迁移后位置：content/shared/findings.py）。"""
import pytest
from content.shared.findings import auto_findings


@pytest.fixture
def basic_metrics():
    return [
        {"win_rate": 0.42, "trade_count": 100, "annual_return": -0.05, "sharpe_ratio": -0.3},
        {"win_rate": 0.48, "trade_count": 80,  "annual_return": 0.02,  "sharpe_ratio": 0.1},
        {"win_rate": 0.45, "trade_count": 120, "annual_return": 0.10,  "sharpe_ratio": 0.5},
    ]


@pytest.fixture
def path_stats():
    return [
        {"dd_lt3_pct": 0.65, "dd_first_pct": 0.40, "stuck_pct": 0.15},
        {"dd_lt3_pct": 0.55, "dd_first_pct": 0.35, "stuck_pct": 0.20},
        {"dd_lt3_pct": 0.60, "dd_first_pct": 0.38, "stuck_pct": 0.18},
    ]


class TestAutoFindings:
    def test_returns_3_findings(self, basic_metrics, path_stats):
        result = auto_findings(path_stats, basic_metrics, passed=False)
        assert len(result) == 3

    def test_finding_structure(self, basic_metrics, path_stats):
        result = auto_findings(path_stats, basic_metrics, passed=False)
        for f in result:
            assert "number" in f
            assert "color" in f
            assert "label" in f
            assert "desc" in f

    def test_low_win_rate_red(self, basic_metrics, path_stats):
        result = auto_findings(path_stats, basic_metrics, passed=False)
        assert result[0]["color"] == "red"  # avg 0.45 < 0.45

    def test_no_path_stats_uses_annual(self, basic_metrics):
        result = auto_findings([None, None, None], basic_metrics, passed=False)
        assert result[1]["label"] == "最差年年化收益"

    def test_rolling_summary_finding3(self, basic_metrics, path_stats):
        rolling = {"n_windows": 10, "n_passed": 7, "pass_rate": 0.70}
        result = auto_findings(path_stats, basic_metrics, passed=True, rolling_summary=rolling)
        assert result[2]["label"] == "滚动窗口通过率"
        assert result[2]["number"] == "70%"

    def test_permutation_appended(self, basic_metrics, path_stats):
        perm = {"percentile": 0.97}
        result = auto_findings(path_stats, basic_metrics, passed=True, permutation_result=perm)
        assert "随机化检验" in result[0]["desc"]

    def test_low_trade_count_warning(self, path_stats):
        metrics = [
            {"win_rate": 0.55, "trade_count": 20, "annual_return": 0.10, "sharpe_ratio": 0.5},
            {"win_rate": 0.55, "trade_count": 80, "annual_return": 0.10, "sharpe_ratio": 0.5},
            {"win_rate": 0.55, "trade_count": 80, "annual_return": 0.10, "sharpe_ratio": 0.5},
        ]
        result = auto_findings(path_stats, metrics, passed=True)
        assert "统计置信度不足" in result[0]["desc"]

    def test_backward_compat_import(self):
        """确认旧路径import仍然可用。"""
        from backtest.path_analysis import auto_findings as af
        assert callable(af)
