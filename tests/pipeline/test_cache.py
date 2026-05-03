"""Stage缓存失效测试。"""
import pytest
from pipeline.cache import compute_cache_key, is_cache_valid, save_cache_meta


class TestCacheKey:
    def test_deterministic(self):
        k1 = compute_cache_key({"key": "kdj", "hold": 5}, "backtest")
        k2 = compute_cache_key({"key": "kdj", "hold": 5}, "backtest")
        assert k1 == k2

    def test_different_config_different_key(self):
        k1 = compute_cache_key({"key": "kdj", "hold": 5}, "backtest")
        k2 = compute_cache_key({"key": "macd", "hold": 5}, "backtest")
        assert k1 != k2

    def test_different_stage_different_key(self):
        k1 = compute_cache_key({"key": "kdj"}, "backtest")
        k2 = compute_cache_key({"key": "kdj"}, "analyze")
        assert k1 != k2

    def test_key_is_hex_string(self):
        k = compute_cache_key({"key": "kdj"}, "data")
        assert len(k) == 16
        assert all(c in "0123456789abcdef" for c in k)


class TestCacheValidation:
    def test_no_meta_file_invalid(self, tmp_path):
        assert is_cache_valid(str(tmp_path), "backtest", {"key": "kdj"}) is False

    def test_matching_key_valid(self, tmp_path):
        config = {"key": "kdj", "hold": 5}
        save_cache_meta(str(tmp_path), "backtest", config)
        assert is_cache_valid(str(tmp_path), "backtest", config) is True

    def test_changed_config_invalid(self, tmp_path):
        save_cache_meta(str(tmp_path), "backtest", {"key": "kdj", "hold": 5})
        assert is_cache_valid(str(tmp_path), "backtest", {"key": "kdj", "hold": 10}) is False
