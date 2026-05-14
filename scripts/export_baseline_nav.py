"""导出 ep03/ep05/ep11 改造前的 NAV 序列，作为 Task 7 回归测试基准。

改造 engine.py step 4 之前**必须先跑这个脚本**，否则没有 baseline 对照。

用法：
    cd ~/PycharmProjects/quant-a-shares
    source venv/bin/activate
    python scripts/export_baseline_nav.py

输出：tests/fixtures/baseline_nav/ep{03,05,11}_baseline.json
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

EPISODES = [
    ("ep03-macd", "ep03"),
    ("ep05-breakout", "ep05"),
    ("ep11-rsi", "ep11"),
]

FIXTURES_DIR = ROOT / "tests" / "fixtures" / "baseline_nav"


def extract_nav_from_cards_html(cards_html_path: Path) -> list[float]:
    """从 output/ep{NN}-{key}/cards.html 抽取嵌入的 nav_data_json。"""
    text = cards_html_path.read_text(encoding="utf-8")
    m = re.search(r'const data\s*=\s*(\[[\d.,e\s\-]+\])', text)
    if not m:
        raise RuntimeError(f"cards.html 里找不到 nav_data: {cards_html_path}")
    return json.loads(m.group(1))


def main() -> None:
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    for output_dir, key in EPISODES:
        cards_path = ROOT / "output" / output_dir / "cards.html"
        if not cards_path.exists():
            raise RuntimeError(
                f"{cards_path} 不存在。请先跑 `python run/cli.py --strategy {key.replace('ep', '')} "
                f"--stage all --hold-days 5` 生成。"
            )
        nav = extract_nav_from_cards_html(cards_path)
        out_path = FIXTURES_DIR / f"{key}_baseline.json"
        out_path.write_text(
            json.dumps({"nav": nav, "n_points": len(nav)}, indent=2),
            encoding="utf-8",
        )
        print(f"✓ {key}: {len(nav)} 个点 → {out_path}")


if __name__ == "__main__":
    main()
