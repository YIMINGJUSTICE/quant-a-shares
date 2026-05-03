"""公众号matplotlib图表生成测试。"""
import pytest
import pandas as pd
import numpy as np
import os
from content.wechat.charts import (
    plot_nav_comparison,
    plot_monthly_heatmap,
    plot_mc_distribution,
    plot_robustness,
    setup_style,
)


class TestChartGeneration:
    @pytest.fixture
    def output_dir(self, tmp_path):
        return str(tmp_path)

    def test_setup_style_no_error(self):
        setup_style()

    def test_nav_comparison(self, output_dir):
        dates = pd.date_range("2022-01-04", periods=60, freq="B")
        strategy_nav = pd.Series(np.cumprod(1 + np.random.normal(0.001, 0.01, 60)), index=dates)
        benchmark_nav = pd.Series(np.cumprod(1 + np.random.normal(0.0005, 0.008, 60)), index=dates)
        path = os.path.join(output_dir, "nav.png")
        plot_nav_comparison(strategy_nav, benchmark_nav, path)
        assert os.path.exists(path)
        assert os.path.getsize(path) > 1000

    def test_monthly_heatmap(self, output_dir):
        data = pd.DataFrame(
            np.random.normal(0, 0.05, (3, 12)),
            index=[2022, 2023, 2024],
            columns=range(1, 13),
        )
        path = os.path.join(output_dir, "heatmap.png")
        plot_monthly_heatmap(data, path)
        assert os.path.exists(path)

    def test_mc_distribution(self, output_dir):
        terminal_values = list(np.random.lognormal(0, 0.3, 1000))
        path = os.path.join(output_dir, "mc.png")
        plot_mc_distribution(terminal_values, var_5=0.7, var_95=1.4, path=path)
        assert os.path.exists(path)

    def test_robustness_chart(self, output_dir):
        path = os.path.join(output_dir, "robust.png")
        plot_robustness(
            param_name="K_OVERSOLD",
            param_values=[16, 18, 20, 22, 24],
            sharpe_values=[0.8, 0.9, 1.0, 0.95, 0.85],
            path=path,
        )
        assert os.path.exists(path)
