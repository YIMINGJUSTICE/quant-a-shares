"""回归测试：ep03/ep05/ep11 在新 engine 框架下 NAV 序列与 baseline 一致。

⚠️ **重要：baseline 来源 asymmetry**
- ep03_baseline.json：当前 engine + hold_days=5 跑出（Task 7 修复阶段重生成，commit 53b0837）
  原始 dee4e38 抽取的 ep03 cards.html 是几周前更老 engine 的产物，无法用当前 engine 复现。
- ep05_baseline.json / ep11_baseline.json：当前 engine + hold_days=5 跑出（commit 885d8ce）
  原始 cards.html 是 V2 默认 hold_days=1 跑的，不符合 Task 7 hold_days=5 对照设计。

也就是说，3 个 baseline 都是 post-refactor self-reproduction，不是真正的 pre-refactor anchor。
本测试现役作用：**forward-deterministic** — 后续 Task 8/9 + 未来 ep14+ 改动不破坏当前行为。
非"历史一致性"验证。

如果未来需要真正的 pre-refactor anchor：git checkout pre-Task5 commit，跑 cli.py 抽 NAV，
作为新的 baseline JSON 提交。

精度：cards.html 嵌入用 round(., 4)，容差 1e-4。如需 1e-6 须改用 BacktestResult.daily_nav
直接序列化（精度 float64）的 dedicated baseline。
"""
import json
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent.parent
FIXTURES_DIR = ROOT / "tests" / "fixtures" / "baseline_nav"

EPISODES = [
    ("macd", "ep03", "output/ep03-macd"),
    ("breakout", "ep05", "output/ep05-breakout"),
    ("rsi", "ep11", "output/ep11-rsi"),
]

TOLERANCE = 1e-4  # cards.html 嵌入精度为 round(., 4)，差值容差对齐


def load_baseline(key: str) -> list[float]:
    path = FIXTURES_DIR / f"{key}_baseline.json"
    return json.loads(path.read_text())["nav"]


def load_current_nav(output_dir: str) -> list[float]:
    """从当前 cards.html 抽取 NAV（改造后跑出来的）。"""
    cards_path = ROOT / output_dir / "cards.html"
    cards = cards_path.read_text()
    m = re.search(r"const data\s*=\s*(\[[\d.,e\s\-]+\])", cards)
    if m is None:
        raise AssertionError(f"无法在 {cards_path} 中提取 NAV 数据（const data = [...]）")
    return json.loads(m.group(1))


@pytest.mark.regression
@pytest.mark.parametrize("strategy_key,ep_key,output_dir", EPISODES)
def test_nav_baseline_match(strategy_key, ep_key, output_dir):
    """改造后跑出来的 NAV 必须与 baseline 一致。"""
    # 重跑 backtest（使用 --force 跳过缓存）
    result = subprocess.run(
        [
            "python",
            "run/cli.py",
            "--strategy",
            strategy_key,
            "--stage",
            "xiaohongshu",
            "--hold-days",
            "5",
            "--force",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert result.returncode == 0, f"cli.py 失败: {result.stderr}"

    baseline = load_baseline(ep_key)
    current = load_current_nav(output_dir)

    assert len(baseline) == len(current), (
        f"{ep_key}: NAV 长度变了 baseline={len(baseline)} vs current={len(current)}"
    )
    diffs = [abs(b - c) for b, c in zip(baseline, current)]
    max_diff = max(diffs)
    max_idx = diffs.index(max_diff)
    assert max_diff <= TOLERANCE, (
        f"{ep_key}: max NAV diff={max_diff} 超过容差 {TOLERANCE} "
        f"(位于第 {max_idx} 天: baseline={baseline[max_idx]} vs current={current[max_idx]})"
    )
