"""DAG编排器测试。"""
import pytest
from pipeline.runner import resolve_stages


class TestResolveStages:
    def test_all_returns_all_stages(self):
        stages = resolve_stages("all")
        assert stages == ["data", "factor", "signal", "backtest", "analyze", "xiaohongshu", "wechat"]

    def test_single_stage_includes_deps(self):
        stages = resolve_stages("backtest")
        assert stages == ["data", "factor", "signal", "backtest"]

    def test_analyze_includes_factor(self):
        stages = resolve_stages("analyze")
        assert "factor" in stages
        assert "backtest" in stages

    def test_xiaohongshu_only(self):
        stages = resolve_stages("xiaohongshu")
        assert stages[-1] == "xiaohongshu"
        assert "wechat" not in stages

    def test_wechat_only(self):
        stages = resolve_stages("wechat")
        assert stages[-1] == "wechat"
        assert "xiaohongshu" not in stages
