import pytest
from data.config_loader import load_params


def test_load_params_returns_dict(params):
    assert isinstance(params, dict)


def test_load_params_has_required_keys(params):
    required = ["data", "universe", "market_regime", "risk"]
    for key in required:
        assert key in params, f"params.yaml 缺少顶层键: {key}"


def test_load_params_universe_symbols(params):
    symbols = params["universe"]["index_symbols"]
    assert "000300.XSHG" in symbols
    assert "000905.XSHG" in symbols


def test_load_params_risk_values_in_range(params):
    risk = params["risk"]
    assert 0 < risk["stop_loss_pct"] < 0.20
    assert 0 < risk["single_trade_risk_pct"] < 0.05


def test_load_params_calls_function_directly():
    """直接调用 load_params()，确保函数本身可正常工作。"""
    result = load_params()
    assert isinstance(result, dict)
    assert "data" in result


def test_load_params_raises_on_missing_file():
    """文件不存在时应抛出描述性 FileNotFoundError。"""
    with pytest.raises(FileNotFoundError, match="配置文件不存在"):
        load_params(config_path="/nonexistent/path/params.yaml")
