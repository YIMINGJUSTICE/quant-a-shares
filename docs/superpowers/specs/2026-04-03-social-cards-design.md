# 社媒策略体检卡生成器 设计文档

> **For agentic workers:** Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 每次跑完回测后，自动生成一套可直接截图发小红书的策略体检卡（封面卡 + 策略体检卡）。

**Architecture:** Python 读取 BacktestResult 数据，填入独立 HTML 模板，生成自包含 HTML 文件。每张卡片固定宽度 390px，浏览器打开后逐张截图发帖。模板分离——CSS/HTML 在 `.html` 模板文件中，Python 只做数据填充。

**Tech Stack:** Python 3.10+, Jinja2（模板填充）, Chart.js CDN（净值曲线），纯 HTML/CSS

**为什么用 Jinja2 而不是 f-string：** 现有 `report.py` 把 HTML/CSS 嵌入 Python f-string，修改样式必须改 Python 文件。社媒卡片需要频繁调整视觉细节（颜色、间距、字号），用独立 `.html` 模板文件可以直接在浏览器里预览调整效果，Python 层只做数据填充，互不干扰。

---

## 文件结构

```
backtest/
  templates/
    cover_c.html          # 封面C：单策略问题钩子型
    cover_b.html          # 封面B：双策略预告型
    strategy_card.html    # 策略体检卡（含净值曲线）
  social_cards.py         # 数据填充 + HTML 输出
```

---

## 视觉规范

### 通用
- 背景色：`#fffbf5`（奶油白）
- 顶部渐变条：`linear-gradient(90deg, #ea580c, #f97316, #fbbf24, #f59e0b)`，高度 6px
- 圆角：20px
- 字体：`-apple-system, BlinkMacSystemFont, "PingFang SC", "Helvetica Neue", sans-serif`
- 卡片宽度：390px（高度自适应内容）
- 品牌名：`量化验证室`

### 颜色语义
- 橙色主色：`#f97316`
- 橙色辅色：`#c2773a`（标签/小字）
- 背景块：`#fff7ed`，边框 `#fed7aa`
- 分割线：`#fde68a`
- 失败/亏损：`#ef4444`（红）
- 通过/盈利：`#16a34a`（绿）
- 中性/数量：`#f97316`（橙）

---

## BacktestResult 数据结构（来自 backtest/__init__.py）

```python
@dataclass
class BacktestResult:
    trades: List[TradeRecord]
    daily_nav: pd.Series       # index=date, value=净值比（初始=1.0）
    metrics: Dict[str, float]  # 键：win_rate, annual_return, max_drawdown,
                               #      sharpe_ratio, pnl_ratio, trade_count
    by_signal: Dict[str, Dict]  # 键固定为 "A"/"B"/"C"，仅用于旧版报告
```

**注意：**
- `metrics["max_drawdown"]` 存储为正数（0.05 表示 -5% 回撤），展示时需加负号
- `metrics["win_rate"]` 为 0.0-1.0 小数，展示时乘以 100
- `metrics["trade_count"]` 为 float，需转 int

---

## social_cards.py 数据映射

### 从 BacktestResult 提取的字段

```python
def _extract_card_data(result: BacktestResult, years: float) -> dict:
    """从 BacktestResult 提取模板所需数据，含格式化。"""
    m = result.metrics
    n_trades = int(m.get("trade_count", 0))

    return {
        "win_rate_pct":     f"{m.get('win_rate', 0) * 100:.0f}%",
        "annual_return_pct": _fmt_pct(m.get("annual_return", 0)),
        "max_drawdown_pct":  _fmt_pct(-abs(m.get("max_drawdown", 0))),  # 强制负号
        "sharpe":            f"{m.get('sharpe_ratio', 0):.1f}",
        "trades_per_year":   f"~{round(n_trades / years)}" if years > 0 and n_trades > 0 else "N/A",
        "nav_data_json":     _nav_to_json(result.daily_nav),
        "nav_labels_json":   _nav_labels_json(result.daily_nav),
        "is_bad_wr":         m.get("win_rate", 0) < 0.50,
        "is_bad_annual":     m.get("annual_return", 0) < 0,
        "is_bad_dd":         m.get("max_drawdown", 0) > 0.10,
        "is_bad_sharpe":     m.get("sharpe_ratio", 0) < 0,
    }

def _fmt_pct(v: float) -> str:
    """格式化百分比，正数带+号。"""
    return f"{v*100:+.1f}%" if v != 0 else "0.0%"

def _nav_to_json(nav: pd.Series) -> str:
    """净值 Series → JSON 数组字符串，空时返回 '[]'。"""
    if nav is None or nav.empty:
        return "[]"
    return json.dumps([round(float(v), 4) for v in nav.values])

def _nav_labels_json(nav: pd.Series) -> str:
    """日期 Series 索引 → 月份标签 JSON，空时返回 '[]'。"""
    if nav is None or nav.empty:
        return "[]"
    labels = []
    step = max(1, len(nav) // 12)
    for i, idx in enumerate(nav.index):
        d = idx.date() if hasattr(idx, 'date') else idx
        labels.append(str(d.strftime("%m月")) if i % step == 0 else "")
    return json.dumps(labels)
```

### trades_per_year 计算规则
- `years = len(daily_nav) / 252`（以交易日估算年数）
- `trades_per_year = round(trade_count / years)` → 显示为 `~90`
- 边界：`trade_count == 0` 或 `years == 0` → 显示 `"N/A"`

### passed 判断规则
`passed` 由调用方手动传入（不自动判断）。理由：同一策略 2022 年亏损、2024 年盈利，"通过"语义需要人工决定。

---

## API 接口

### 单策略帖子（cover_type="c"）

```python
from backtest import BacktestResult
from backtest.social_cards import generate_social_cards

generate_social_cards(
    # 三段回测结果（--split 模式的三个独立 BacktestResult）
    result_train=result_2022,       # BacktestResult，2022 训练集
    result_val=result_2023,         # BacktestResult，2023 验证集
    result_test=result_2024,        # BacktestResult，2024 测试集（净值曲线取此段）

    # 策略信息（纯展示用，不从 BacktestResult 读取）
    signal_type="EOD",
    strategy_name="尾盘涨幅选股策略",
    strategy_conditions="涨幅 4-5% · 换手 3-12% · 量比 >1.5 · MA多头",
    passed=False,                   # 人工判断是否通过验证

    # 核心结论（支持 HTML：<strong>、<span class="highlight">）
    insight="<strong>为什么失败？</strong>A股T+1制度让所有信号天然滞后一天...",

    # 封面C专用：封面上描述被验证策略的一句话（独立于 insight，简短口语化）
    cover_description="小红书上最多人分享的"尾盘涨幅选股法"",

    # 封面配置
    cover_type="c",                 # "c"=单策略问题钩子型
    issue_num=1,                    # 第几期

    # 输出
    output_path="output/cards_eod.html",
    auto_open=True,
)
```

### 双策略帖子（cover_type="b"）

```python
generate_social_cards(
    result_train=result_2022,
    result_val=result_2023,
    result_test=result_2024,

    signal_type="BREAKOUT",
    strategy_name="量价突破续涨策略",
    strategy_conditions="突破20日高点 · 放量 · 多头排列",
    passed=True,
    insight="...",

    cover_type="b",
    issue_num=2,

    # cover_type="b" 额外参数：封面上要预告的第二个策略
    cover_b_strategy_1_name="EOD 尾盘涨幅策略",
    cover_b_strategy_1_result="年化 -0.4%",
    cover_b_strategy_1_pass=False,
    cover_b_strategy_2_name="量价突破续涨策略",
    cover_b_strategy_2_result="年化 +18%",
    cover_b_strategy_2_pass=True,

    output_path="output/cards_breakout.html",
    auto_open=True,
)
```

### 函数签名

```python
def generate_social_cards(
    result_train: BacktestResult,
    result_val: BacktestResult,
    result_test: BacktestResult,
    signal_type: str,
    strategy_name: str,
    strategy_conditions: str,
    passed: bool,
    insight: str,
    cover_type: str,                     # "b" 或 "c"
    issue_num: int,
    output_path: str,
    auto_open: bool = True,
    # cover_type="b" 专用（cover_type="c" 时忽略）
    cover_b_strategy_1_name: str = "",
    cover_b_strategy_1_result: str = "",
    cover_b_strategy_1_pass: bool = False,
    cover_b_strategy_2_name: str = "",
    cover_b_strategy_2_result: str = "",
    cover_b_strategy_2_pass: bool = False,
    # cover_type="c" 专用
    cover_description: str = "",     # 封面上描述被验证策略的一句话（口语化，简短）
) -> str:
    """生成社媒卡片 HTML，返回输出文件绝对路径。
    自动创建 output_path 的父目录（mkdir parents=True, exist_ok=True）。
    """
```

---

## 模板变量完整列表

### 封面C（cover_c.html）

| 变量 | 类型 | 来源 | 示例值 |
|------|------|------|--------|
| `issue_num` | int | 参数 | `1` |
| `strategy_desc` | str | `cover_description` 参数 | `"小红书上最多人分享的"尾盘涨幅选股法""` |
| `avg_win_rate` | str | result_test（测试集胜率） | `"37%"` |
| `worst_annual` | str | min(三段年化)，由 Python 层计算 | `"-5.0%"` |
| `trades_per_year` | str | result_test | `"~90"` |

### 封面B（cover_b.html）

| 变量 | 类型 | 来源 | 示例值 |
|------|------|------|--------|
| `issue_num` | int | 参数 | `2` |
| `strategy_1_name` | str | `cover_b_strategy_1_name` | `"EOD 尾盘涨幅策略"` |
| `strategy_1_result` | str | `cover_b_strategy_1_result` | `"年化 -0.4%"` |
| `strategy_1_pass` | bool | `cover_b_strategy_1_pass` | `False` |
| `strategy_2_name` | str | `cover_b_strategy_2_name` | `"量价突破续涨策略"` |
| `strategy_2_result` | str | `cover_b_strategy_2_result` | `"年化 +18%"` |
| `strategy_2_pass` | bool | `cover_b_strategy_2_pass` | `True` |

### 策略体检卡（strategy_card.html）

| 变量 | 类型 | 来源 | 示例值 |
|------|------|------|--------|
| `signal_type` | str | 参数 | `"EOD"` |
| `strategy_name` | str | 参数 | `"尾盘涨幅选股策略"` |
| `strategy_conditions` | str | 参数 | `"涨幅 4-5% · 换手 3-12%..."` |
| `passed` | bool | 参数 | `False` |
| `year_1_label` | str | 固定 | `"2022 · 训练集"` |
| `year_1_annual` | str | result_train | `"-5.0%"` |
| `year_1_wr` | str | result_train | `"胜率 35%"` |
| `year_1_bad` | bool | result_train | `True` |
| `year_2_label` | str | 固定 | `"2023 · 验证集"` |
| `year_2_annual` | str | result_val | `"-0.4%"` |
| `year_2_wr` | str | result_val | `"胜率 37%"` |
| `year_2_bad` | bool | result_val | `True` |
| `year_3_label` | str | 固定 | `"2024 · 测试集"` |
| `year_3_annual` | str | result_test | `"-0.4%"` |
| `year_3_wr` | str | result_test | `"胜率 35%"` |
| `year_3_bad` | bool | result_test | `True` |
| `avg_win_rate` | str | result_test | `"37%"` |
| `max_drawdown` | str | result_test | `"-5%"` |
| `sharpe` | str | result_test | `"-0.3"` |
| `trades_per_year` | str | result_test | `"~90"` |
| `is_bad_wr` | bool | result_test | `True` |
| `is_bad_annual` | bool | result_test | `True` |
| `is_bad_dd` | bool | result_test | `True` |
| `is_bad_sharpe` | bool | result_test | `True` |
| `nav_data_json` | str | result_test | `"[1.0, 0.998, ...]"` |
| `nav_labels_json` | str | result_test | `'["1月","","",...]'` |
| `nav_color` | str | passed | `"#ef4444"` 或 `"#16a34a"` |
| `insight` | str | 参数 | HTML 字符串 |
| `data_source` | str | 固定 | `"BaoStock 全量A股 2022-2024"` |
| `universe` | str | 固定 | `"沪深主板 100-500亿市值 · 万五双向手续费"` |

### 边界处理

| 情况 | 处理方式 |
|------|---------|
| `daily_nav` 为空 | `nav_data_json = "[]"`，图表区显示空白 |
| `trade_count == 0` | `trades_per_year = "N/A"`，`avg_win_rate = "N/A"` |
| `max_drawdown == 0` | `is_bad_dd = False`（橙色中性，非红色） |
| `annual_return == 0` | `is_bad_annual = False`（橙色中性） |

---

## smoke_test.py 集成

### 前提：重构 --split 分支

**当前代码（`smoke_test.py` 第 430-441 行）：** `--split` 分支在 `for` 循环内赋给临时变量 `r`，每轮循环覆盖，三段结果不保留。

**需要的改动：** 将循环改为按序赋值给三个独立变量：

```python
# 重构后的 --split 分支（伪代码）
if args.split:
    periods = [
        ("2022（training）",   "2022-01-01", "2022-12-31"),
        ("2023（validation）", "2023-01-01", "2023-12-31"),
        ("2024（test）",       "2024-01-01", "2024-12-31"),
    ]
    split_results = []
    for label, p_start, p_end in periods:
        engine = BacktestEngine(BACKTEST_PARAMS)
        r = run_backtest(engine, ...)
        _print_metrics(label, r, len(r.trades))
        _print_path_analysis(r.trades, trading_days, _bars_by_date)
        split_results.append(r)

    result_train, result_val, result_test = split_results

    if args.social_cards:
        generate_social_cards(
            result_train=result_train,
            result_val=result_val,
            result_test=result_test,
            output_path=args.social_cards,
            # 其余参数硬编码在 smoke_test.py 内（insight、cover_description 等）
            ...
        )
```

此重构不影响现有的 `_print_metrics` / `_print_path_analysis` 输出逻辑。

命令行示例：
```bash
python run/smoke_test.py --split --social-cards output/cards_eod.html
```

---

## 不在范围内

- 自动截图（手动截图，不引入 Playwright）
- 多策略对比卡（留待后续）
- 上传/发布功能
- 命令行直接传入 insight 文字（字符串太长，在代码中传入）
