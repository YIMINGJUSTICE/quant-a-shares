# run/screenshot_cards.py
"""卡片自动截图工具（playwright）。

用法：
    python run/screenshot_cards.py output/eod/cards.html
    python run/screenshot_cards.py output/eod/cards.html --out output/eod/screenshots/

输出：
    封面.png / 数据卡.png / 结论卡.png（390×520，精确裁切，无多余边距）
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path


def screenshot_cards(html_path: str, output_dir: str | None = None) -> list[str]:
    """对 cards.html 中的所有卡片各截一张 PNG（支持3张或5张）。

    Args:
        html_path:  cards.html 的路径（本地文件）
        output_dir: 截图保存目录，默认与 html_path 同目录下的 screenshots/

    Returns:
        PNG 的绝对路径列表
    """
    from playwright.sync_api import sync_playwright

    html_abs  = Path(html_path).resolve()
    out_dir   = Path(output_dir) if output_dir else html_abs.parent / "screenshots"
    out_dir.mkdir(parents=True, exist_ok=True)

    # 3张旧模式 / 5张新模式；6张及以上从 HTML 标签文本动态读取
    names_3 = ["封面", "数据卡", "结论卡"]
    names_5 = ["封面", "扫盲卡", "数据卡", "结论卡", "免责声明"]
    saved   = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page    = browser.new_page(
            viewport={"width": 900, "height": 1800},
            device_scale_factor=3,   # 3x 高清，输出 1170×1560px
        )

        # 加载本地 HTML（需要 file:// 协议）
        page.goto(f"file://{html_abs}")

        # 等待 Chart.js 渲染（CDN加载 + JS执行）
        try:
            page.wait_for_load_state("networkidle", timeout=15000)
        except Exception:
            pass
        time.sleep(3)  # Chart.js 渲染额外等待

        cards = page.query_selector_all(".card")
        n = len(cards)

        if n == 5:
            names = names_5
        elif n == 3:
            names = names_3
        elif n >= 6:
            # 从 .page-hint-text 标签动态读取名称（去掉 "· 第X张" 后缀）
            hint_els = page.query_selector_all(".page-hint-text")
            names = []
            for el in hint_els:
                txt = el.inner_text().split("·")[0].strip()
                names.append(txt if txt else f"卡片{len(names)+1}")
            if len(names) != n:
                names = [f"卡片{i+1}" for i in range(n)]
        else:
            print(f"[截图] 警告：找到 {n} 张卡片，期望 3/5/6 张", file=sys.stderr)
            names = [f"卡片{i+1}" for i in range(n)]

        for i, card in enumerate(cards):
            name     = names[i] if i < len(names) else f"卡片{i+1}"
            out_path = str(out_dir / f"{name}.png")
            card.screenshot(path=out_path)
            saved.append(out_path)
            print(f"[截图] {name} → {out_path}")

        browser.close()

    return saved


def main():
    parser = argparse.ArgumentParser(description="社媒卡片自动截图")
    parser.add_argument("html", help="cards.html 路径")
    parser.add_argument("--out", default=None, help="截图输出目录")
    args = parser.parse_args()

    paths = screenshot_cards(args.html, args.out)
    print(f"\n[完成] 共截图 {len(paths)} 张")

    # macOS：用 Preview 批量打开截图
    import subprocess, platform
    if platform.system() == "Darwin" and paths:
        subprocess.run(["open"] + paths)


if __name__ == "__main__":
    main()
