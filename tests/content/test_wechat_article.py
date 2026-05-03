"""公众号文章渲染测试。"""
import pytest
from content.wechat.article import render_article


@pytest.fixture
def article_data():
    return {
        "strategy_name": "KDJ超卖金叉",
        "test_years": 3,
        "issue_num": 9,
        "publish_date": "2026-05-02",
        "abstract": "本文验证KDJ超卖金叉策略在2022-2024年全A股市场的表现。",
        "indicator_theory": "KDJ由RSV经两次平滑得到K、D值，J=3K-2D。",
        "trading_rules": "K<20进入超卖区 + K上穿D形成金叉 → T+1开盘买入，持有5个交易日卖出。",
        "param_rationale": "使用标准参数9/3/3，不做参数优化。",
        "data_source": "BaoStock全量A股日线数据，含已退市股票。",
        "cost_model": "佣金万五（双向），印花税卖出千一（2023年8月28日后减半），滑点0.1%。",
        "bias_handling": "包含退市股票，消除幸存者偏差。",
        "validation_framework": "Walk-Forward / Permutation / Monte Carlo / 稳健性检验",
        "results_table": "| 指标 | 2022 | 2023 | 2024 |\n|------|------|------|------|\n| 胜率 | 35% | 42% | 41% |",
        "conclusion": "KDJ超卖金叉策略在A股市场整体无效。",
        "ic_analysis": "IC均值 = -0.02",
        "icir_analysis": "ICIR = -0.15",
        "quantile_analysis": "分5组回测无单调性。",
        "drawdown_analysis": "最大回撤42%，发生在2022年4月。",
        "walk_forward": "通过率18%。",
        "permutation_test": "p=0.73，不显著。",
        "monte_carlo": "VaR(5%)终值 = 0.65。",
        "robustness_check": "K阈值±20%，Sharpe变化12%，稳健。",
        "deflated_sharpe": "p=0.85，不显著。",
    }


class TestRenderArticle:
    def test_returns_string(self, article_data):
        result = render_article(article_data)
        assert isinstance(result, str)

    def test_contains_title(self, article_data):
        result = render_article(article_data)
        assert "KDJ超卖金叉" in result
        assert "3年全A股实证研究" in result

    def test_contains_sections(self, article_data):
        result = render_article(article_data)
        assert "## 1. 策略定义" in result
        assert "## 4. 回测结果" in result
        assert "## 6. 结论" in result

    def test_contains_disclaimer(self, article_data):
        result = render_article(article_data)
        assert "免责声明" in result

    def test_missing_chart_paths_ok(self, article_data):
        """图表路径为空时不应报错。"""
        result = render_article(article_data)
        assert "![" not in result
