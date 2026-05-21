"""DAG编排器。按依赖顺序执行Stage。"""
import logging

from pipeline.stages import STAGE_ORDER, STAGE_DEPS, STAGES
from pipeline.cache import is_cache_valid, save_cache_meta

logger = logging.getLogger(__name__)


def resolve_stages(target: str) -> list:
    """解析目标Stage及其所有依赖，按执行顺序返回。

    Args:
        target: "all" 或具体Stage名称

    Returns:
        按依赖拓扑排序的Stage名称列表
    """
    if target == "all":
        return list(STAGE_ORDER)

    needed = set()

    def _collect(stage_name):
        if stage_name in needed:
            return
        needed.add(stage_name)
        for dep in STAGE_DEPS.get(stage_name, []):
            _collect(dep)

    _collect(target)
    return [s for s in STAGE_ORDER if s in needed]


def run(
    strategy_key: str,
    target_stage: str = "all",
    force: bool = False,
    **kwargs,
):
    """执行到目标Stage为止（含其所有依赖）。

    Args:
        strategy_key: 策略标识（如 "kdj"）
        target_stage: 目标Stage名称或 "all"
        force: True时忽略缓存，强制重新执行
        **kwargs: 传递给各Stage的额外参数（max_stocks, hold_days等）
    """
    from pathlib import Path
    from run.strategy_registry import get_registry

    cfg = get_registry()[strategy_key]
    stages_to_run = resolve_stages(target_stage)

    context = {
        "strategy_key": strategy_key,
        "strategy_config": cfg,
    }

    # 输出目录
    output_dir = f"output/ep{cfg.issue_num:02d}-{strategy_key}"
    stage_data_dir = f"{output_dir}/stage_data"

    # 已发布保护：published.lock 存在时拒绝重跑，防止历史数据被覆盖
    lock_path = Path(output_dir) / "published.lock"
    if lock_path.exists() and not force:
        raise RuntimeError(
            f"策略 '{strategy_key}' 已标记为已发布（{lock_path}）。\n"
            f"历史发布数据受保护，禁止覆盖。\n"
            f"如需强制重跑请加 --force 参数，但这会改变已发布的对照基准数据。"
        )

    # 缓存配置
    cache_config = {"key": strategy_key, "hold_days": kwargs.get("hold_days", 1)}

    for stage_name in stages_to_run:
        stage = STAGES[stage_name]

        # 检查缓存
        if not force and is_cache_valid(stage_data_dir, stage_name, cache_config):
            logger.info(f"Stage '{stage_name}' cache hit, skipping")
            continue

        logger.info(f"Running Stage '{stage_name}'...")
        context = stage.run(context, **kwargs)

        # 保存缓存元数据
        save_cache_meta(stage_data_dir, stage_name, cache_config)

    return context
