"""Stage缓存失效机制。基于策略配置+代码版本的SHA256指纹。"""
import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any, Dict


def _get_git_sha() -> str:
    """获取当前git HEAD SHA。失败时返回'unknown'。"""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=5
        )
        return result.stdout.strip() if result.returncode == 0 else "unknown"
    except Exception:
        return "unknown"


def compute_cache_key(strategy_config: Dict[str, Any], stage_name: str) -> str:
    """基于策略配置+代码版本生成缓存指纹（SHA256前16位hex）。"""
    config_str = json.dumps(strategy_config, sort_keys=True, default=str)
    git_sha = _get_git_sha()
    raw = f"{config_str}|{git_sha}|{stage_name}"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def save_cache_meta(stage_data_dir: str, stage_name: str, strategy_config: Dict[str, Any]) -> None:
    """保存缓存元数据到 {stage_name}.meta.json。"""
    meta_path = Path(stage_data_dir) / f"{stage_name}.meta.json"
    meta_path.parent.mkdir(parents=True, exist_ok=True)
    meta = {"cache_key": compute_cache_key(strategy_config, stage_name)}
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)


def is_cache_valid(stage_data_dir: str, stage_name: str, strategy_config: Dict[str, Any]) -> bool:
    """检查缓存是否有效。"""
    meta_path = Path(stage_data_dir) / f"{stage_name}.meta.json"
    if not meta_path.exists():
        return False
    try:
        with open(meta_path, "r", encoding="utf-8") as f:
            meta = json.load(f)
        return meta.get("cache_key") == compute_cache_key(strategy_config, stage_name)
    except (json.JSONDecodeError, KeyError):
        return False
