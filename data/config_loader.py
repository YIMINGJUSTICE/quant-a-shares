from pathlib import Path
from typing import Union, Optional
import yaml


def load_params(config_path: Optional[Union[str, Path]] = None) -> dict:
    """
    加载 params.yaml 配置文件。

    Args:
        config_path: 配置文件路径，默认为 config/params.yaml（相对于项目根目录）

    Returns:
        配置字典

    Raises:
        FileNotFoundError: 配置文件不存在时抛出
    """
    if config_path is None:
        config_path = Path(__file__).parent.parent / "config" / "params.yaml"

    config_path = Path(config_path)
    if not config_path.exists():
        raise FileNotFoundError(f"配置文件不存在: {config_path}")

    with open(config_path) as f:
        return yaml.safe_load(f)
