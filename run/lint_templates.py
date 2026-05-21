"""小红书卡片模板 lint 检查器。

用法（独立运行）：
    python run/lint_templates.py

或在其他脚本中调用：
    from run.lint_templates import lint_all, print_report
    results = lint_all()
    print_report(results)
    # 若有 error 级别违规，可 sys.exit(1)
"""
from __future__ import annotations
import re
from pathlib import Path
from dataclasses import dataclass, field

TEMPLATE_DIR = Path(__file__).parent.parent / "content/xiaohongshu/templates"

# ── 违规规则定义 ────────────────────────────────────────────────────────────────
# (正则, 说明, 级别)  级别: "error" | "warning"
RULES: list[tuple[str, str, str]] = [

    # ── 卡片结构 ─────────────────────────────────────────────────────────────
    (
        r'border-radius\s*:\s*20px',
        "卡片圆角应为 0（`--card-radius`），禁用 20px",
        "error",
    ),
    (
        r'\.(?:card|strategy-card|cover-card)[^}]*?border-radius\s*:\s*(?!0)[0-9]+px',
        "卡片容器的 border-radius 必须为 0",
        "error",
    ),
    (
        r'top-bar[^}]*?height\s*:\s*6px|height\s*:\s*6px[^}]*?top-bar',
        "顶条高度应为 4px（`--top-bar-height`），禁用 6px",
        "error",
    ),
    (
        r'linear-gradient\s*\([^)]*(?:ea580c|f97316|fbbf24|f59e0b)[^)]*\)',
        "顶条禁用渐变，统一用纯色 `--top-bar-color: #FF6500`",
        "error",
    ),
    (
        r'background\s*:\s*#fffbf5',
        "卡片背景禁用奶油色 #fffbf5，统一用 `--card-bg: #FFFFFF`",
        "error",
    ),

    # ── A股颜色：禁止使用西方惯例色 ──────────────────────────────────────────
    (
        r'(?:color|background(?:-color)?)\s*:\s*#16a34a',
        '禁用西方[绿=好]色 #16a34a；A股正收益用 --color-up: #FF3B30',
        "error",
    ),
    (
        r'(?:color|background(?:-color)?)\s*:\s*#ef4444',
        '禁用西方[红=坏]色 #ef4444；A股负收益用 --color-down: #30D158',
        "error",
    ),
    (
        r'background(?:-color)?\s*:\s*#dcfce7',
        '禁用西方[通过]底色 #dcfce7；A股正收益底色用 --color-up-bg: #FFF2F1',
        "error",
    ),
    (
        r'background(?:-color)?\s*:\s*#fee2e2',
        '禁用西方[失败]底色 #fee2e2；A股负收益底色用 --color-down-bg: #EFF9F3',
        "error",
    ),
    # ── 结果显示：封面不应出现收益数字 ──────────────────────────────────────
    (
        r'strategy[_-]row[_-]result.*?\{\{.*?result',
        "封面卡（cover_b）不应直接显示收益结果数字，会破坏悬念",
        "warning",
    ),
]


@dataclass
class Violation:
    rule_desc: str
    level: str       # "error" | "warning"
    line_no: int
    snippet: str


@dataclass
class TemplateReport:
    name: str
    violations: list[Violation] = field(default_factory=list)

    @property
    def errors(self):   return [v for v in self.violations if v.level == "error"]
    @property
    def warnings(self): return [v for v in self.violations if v.level == "warning"]
    @property
    def ok(self):       return not self.violations


def _strip_comments(text: str) -> str:
    """移除 CSS 和 HTML 注释，避免注释内容触发误报。"""
    text = re.sub(r'/\*.*?\*/', '', text, flags=re.DOTALL)
    text = re.sub(r'<!--.*?-->', '', text, flags=re.DOTALL)
    return text


def _extract_css_blocks(css: str) -> list[tuple[str, str]]:
    """解析 CSS 文本，返回 [(selector, block_body), ...]。"""
    results = []
    for m in re.finditer(r'([^{}]+)\{([^{}]*)\}', css, re.DOTALL):
        selector = m.group(1).strip()
        body     = m.group(2).strip()
        results.append((selector, body))
    return results


def _check_card_radius(css_clean: str) -> list[tuple[int, str]]:
    """专项检查：只有顶层卡片容器（.card / .strategy-card / .cover-card）
    上的 border-radius: 20px 才算违规，badge/chip/pill 排除在外。"""
    violations: list[tuple[int, str]] = []
    card_selectors = re.compile(
        r'\.(?:card|strategy-card|cover-card)\b(?!\s*[-\w])',
        re.IGNORECASE
    )
    for selector, body in _extract_css_blocks(css_clean):
        if card_selectors.search(selector):
            if re.search(r'border-radius\s*:\s*20px', body):
                # 取 block 首行行号（近似）
                snippet = f"{selector[:40]} {{ border-radius: 20px }}"
                violations.append((0, snippet))
    return violations


def lint_file(path: Path) -> TemplateReport:
    report = TemplateReport(name=path.name)
    raw = path.read_text(encoding="utf-8")

    # 只检查 <style> 块内的内容（避免扫到示例数据）
    style_blocks = re.findall(r'<style>(.*?)</style>', raw, re.DOTALL)
    css_text = "\n".join(style_blocks)
    css_clean = _strip_comments(css_text)

    lines = css_clean.splitlines()

    # ── 逐行规则检查（跳过第一条 border-radius，用专项检查替代）──────────
    skip_patterns = {RULES[0][0], RULES[1][0]}   # 两条 border-radius 规则
    for pattern, desc, level in RULES:
        if pattern in skip_patterns:
            continue
        for i, line in enumerate(lines, start=1):
            if re.search(pattern, line, re.IGNORECASE):
                report.violations.append(Violation(
                    rule_desc=desc, level=level,
                    line_no=i, snippet=line.strip()[:80],
                ))
                break  # 每条规则每个文件只报一次

    # ── 卡片圆角专项检查 ────────────────────────────────────────────────────
    for _, snippet in _check_card_radius(css_clean):
        report.violations.append(Violation(
            rule_desc="卡片容器 border-radius 应为 0（`--card-radius`），禁用 20px",
            level="error", line_no=0, snippet=snippet,
        ))

    return report


def lint_all(template_dir: Path = TEMPLATE_DIR) -> list[TemplateReport]:
    templates = sorted(
        p for p in template_dir.glob("*.html")
        if not p.name.startswith("_")
    )
    return [lint_file(p) for p in templates]


def print_report(results: list[TemplateReport]) -> bool:
    """打印 lint 报告，返回 True 表示全部通过（无 error）。"""
    RESET  = "\033[0m"
    RED    = "\033[91m"
    YELLOW = "\033[93m"
    GREEN  = "\033[92m"
    BOLD   = "\033[1m"
    DIM    = "\033[2m"

    total_errors = sum(len(r.errors) for r in results)
    total_warns  = sum(len(r.warnings) for r in results)

    print(f"\n{BOLD}── 模板 Lint 检查 ──────────────────────────────{RESET}")

    for r in results:
        if r.ok:
            print(f"  {GREEN}✅{RESET} {r.name}")
        else:
            icon = f"{RED}❌{RESET}" if r.errors else f"{YELLOW}⚠️ {RESET}"
            print(f"  {icon} {BOLD}{r.name}{RESET}")
            for v in r.violations:
                color = RED if v.level == "error" else YELLOW
                tag   = "ERROR  " if v.level == "error" else "WARNING"
                print(f"       {color}{tag}{RESET}  {v.rule_desc}")
                print(f"       {DIM}L{v.line_no}: {v.snippet}{RESET}")

    print(f"\n{BOLD}结果：{RESET}", end="")
    if total_errors == 0 and total_warns == 0:
        print(f"{GREEN}全部通过 ✅{RESET}")
    else:
        parts = []
        if total_errors:  parts.append(f"{RED}{total_errors} 个错误{RESET}")
        if total_warns:   parts.append(f"{YELLOW}{total_warns} 个警告{RESET}")
        print("  ".join(parts))
    print()

    return total_errors == 0


if __name__ == "__main__":
    import sys
    results = lint_all()
    passed = print_report(results)
    sys.exit(0 if passed else 1)
