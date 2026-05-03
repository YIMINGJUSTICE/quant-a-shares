"""Stage基类和依赖关系测试。"""
import pytest
from pipeline.stages import Stage, STAGE_DEPS


class TestStageDeps:
    def test_data_has_no_deps(self):
        assert STAGE_DEPS["data"] == []

    def test_factor_depends_on_data(self):
        assert "data" in STAGE_DEPS["factor"]

    def test_analyze_depends_on_backtest_and_factor(self):
        assert "backtest" in STAGE_DEPS["analyze"]
        assert "factor" in STAGE_DEPS["analyze"]

    def test_xiaohongshu_depends_on_analyze(self):
        assert "analyze" in STAGE_DEPS["xiaohongshu"]

    def test_wechat_depends_on_analyze(self):
        assert "analyze" in STAGE_DEPS["wechat"]

    def test_xiaohongshu_and_wechat_independent(self):
        assert "wechat" not in STAGE_DEPS["xiaohongshu"]
        assert "xiaohongshu" not in STAGE_DEPS["wechat"]


class TestStageBase:
    def test_cannot_instantiate_abstract(self):
        with pytest.raises(TypeError):
            Stage()
