# quant-a-shares 协作约定

> 本文件是 Claude Code（本地）+ Claude Cowork（云端）协作的"宪法"。
> 两端启动时都要读这一份，以保证认知一致。
> 全局通用规范见 `~/.claude/CLAUDE.md` 和 `~/CLAUDE.md`，本文件只写**项目特有**内容。

---

## 1. 项目身份

- **项目名：** quant-a-shares — A股量化策略验证系统
- **账号：** "量化验证室"（小红书 + 公众号同名）
- **当前阶段：** Phase 1 完成（ep01–11 + 总结帖），V2 pipeline 全面替代 V1
- **下阶段：** Phase 2 多因子分析 + 公众号深度长文双轨

公众号定位：**深度版**（同选题，准论文级实证研究长文，5000–8000 字）。
小红书定位：钩子+科普 5 卡，500 字文案。

---

## 2. 双 Agent 分工

| | Claude Code（本地） | Claude Cowork（云端） |
|---|---|---|
| **主战场** | 数据/回测/代码/pipeline/指标 | 长文写作/文案打磨/编辑 |
| **执行环境** | 完整 shell + Python 调试 | 完整 bash 环境（可跑代码、读写文件） |
| **核心交付** | `output/ep{NN}/` 下的数据产物 + `cowork_brief.md` | 公众号正文、小红书 post 文案 |

两端都能读所有项目文件，差别在分工，不在权限。

---

## 3. 协作接口

### 3.1 Cowork 写公众号长文 / 文案打磨

**推荐起点：** `output/ep{NN}-{key}/cowork_brief.md`
- 含：核心指标、findings、合规清单、目标读者、图表说明
- 看完即可开始写作，不需要再翻其他文件

**按需深入：** `output/ep{NN}-{key}/stage_data/`、`screenshots/`、`charts/`
- 当 brief 信息不足、想看原始数据时

**会话启动顺序（建议）：**
```
1. CLAUDE.md（本文件）           — 协作规则
2. docs/cowork/PROJECT_STATE.md  — 当前进度、活跃 ep、数据状态
3. docs/cowork/KNOWLEDGE.md      — 项目知识库（评论分层/语料/合规/钩子原则）
4. docs/content-plan.yaml        — 各期发布账本
5. output/ep{NN}/cowork_brief.md — 本期写作简报
```

### 3.2 Code 写代码、跑回测、生成数据

入口：`python run/cli.py --strategy {key} --stage all`
跑完后 pipeline 会自动更新 `docs/cowork/PROJECT_STATE.md`，Cowork 切过来时立刻能看到最新状态。

---

## 4. 边界与权限

### 4.1 Cowork 可改

| 范围 | 备注 |
|---|---|
| `content/wechat/` 文章正文（最终输出） | 主战场 |
| `content/xiaohongshu/` post 文案 | 主战场 |
| `content/wechat/templates/article_template.md` | 改动需在 commit message 写理由；至少用过 3 篇原模板再改 |
| `docs/cowork/KNOWLEDGE.md` 软知识区 | 评论洞察、用户语料、文案技巧 |
| `docs/content-plan.yaml` 状态字段 | 仅 `wechat_status` / `xiaohongshu_status` / `interaction_count` 等；不改选题/排期 |

### 4.2 Cowork 不直接改，需走 PROPOSALS 提议

| 范围 | 备注 |
|---|---|
| `CLAUDE.md`（本文件） | 协作规则改动需协商 |
| `docs/cowork/KNOWLEDGE.md` 硬规则区 | 合规雷区、风控触发词 |
| `docs/superpowers/specs/` | 架构决策需协商 |

**提议方式：** 写到 `docs/cowork/PROPOSALS.md`，等用户/Code 在下次会话审阅。

### 4.3 Cowork 不碰

| 范围 | 备注 |
|---|---|
| `backtest/`、`analytics/`、`signals/`、`pipeline/`、`run/` | 代码硬禁区 |
| `output/ep{NN}/cowork_brief.md` | Code 输出，重生不手改 |
| `output/ep{NN}/stage_data/` | 数据产物 |
| `docs/cowork/PROJECT_STATE.md` | pipeline 自动维护，不要手改 |

### 4.4 Code 不碰

- 公众号文章正文（最终成稿）
- 小红书 post.txt 的最终文案打磨

Code 出**模板和数据**，写作打磨交给 Cowork。

---

## 5. 风格与合规（两端共享，必须遵守）

### 5.0 最高写作原则

> **内容至上，字数是结果不是目标。**
> 写完，再压。压不掉的留下，压得掉的删掉。
> 干货文章 2500–3500 字，根据内容丰富度自然波动，不硬定格。

### 5.1 写作风格

**完整策略来源：** `docs/wechat-content-strategy.md`（单一来源，改这个文件即可）。

| 维度 | 设定 |
|---|---|
| 主目标读者 | A 进阶散户（核心粘性）+ C 小白（流量基数）|
| 写作结构 | **渐进深度 4 段**：入门区(B调,~600) → 过渡区(~600) → 专业区(D调,~800) → 收束区(B调,~500) |
| 人格基调 | **B+D 散户同路人 + 较真研究员**（人格化路线，不暴露真实身份）|
| 自称 | 我 / 量化验证室；自嘲时"我们这群散户" |
| 反向定位 | "这个号不告诉你买什么。教你怎么自己判断买不买。数据公开，方法公开，结论你自己得出。卖工具卖知识可以，替你按按钮永远不行。" |
| 公众号字数 | 单期深度/总结/合集 2500–3500（内容丰富度自然波动）；独家/思考 2000–2500；月度答疑 1500–2500 |
| 公众号节奏 | 每周 1 篇深度，雷打不动；每月 1 篇粉丝答疑 |
| 小红书字数 | 500（科技品类最优）|

### 5.1.1 人格画像（写作时参照）

```yaml
语气分布:
  入门区: B 主导 — "我以前也信这个 / 这个我也用过好几年"
  专业区: D 主导 — 严谨术语，数据驱动
  收束区: B 回归 — "数据是这样，怎么用是你的事"
情绪表达:
  允许: 自嘲、惊讶、沉默、愣神
  禁止: 装逼、嘲弄读者、假装无所不知
红线:
  - 不端架子（不说"专业的人都知道"）
  - 不堆术语显摆
  - 敢说"我也不确定，但数据显示..."
  - 自嘲可以，嘲弄读者绝对不行
```

### 5.2 文案钩子原则（小红书 + 公众号封面/标题通用）

- **封面/标题不暴露结论或具体数据**，悬念 > 数据
- ❌ "胜率仅 35% 还是亏 27%"、"年化 -67%"
- ✅ "我测了 11 种选股法，结论意外"、"用了 10 年的 MACD，第一次认真测了一下"

### 5.3 合规雷区（小红书，新账号未实名时尤其严格；公众号宽松但仍避免）

**绝对化表述（替换）：**
- "必跌""必涨""总跌" → "历史上多数时候下跌"

**金融触发词（替换）：**
- "胜率" → "历史上涨比例"
- "操作建议""持股等反弹" → 删掉，不发表操作意见

**简介禁忌（小红书）：**
- 简介里不放免责声明（被风控关联诈骗账号）
- 简介里不出现金融建议词汇
- 用口语化个人爱好定位

**免责声明位置（小红书）：**
- 帖子结尾：「以上是历史数据记录，不是操作建议，投资有风险自己判断」

---

## 6. 关键文件指针

| 用途 | 路径 |
|---|---|
| **公众号内容策略（单一来源，改这个）** | `docs/wechat-content-strategy.md` |
| 第一篇宣言骨架 | `docs/wechat/draft-ep00-manifesto-outline.md` |
| 公众号文章模板 | `content/wechat/templates/article_template.md` |
| 小红书卡片模板 | `content/xiaohongshu/templates/`（v2 pipeline）/ `backtest/templates/`（v1） |
| V2 pipeline 设计 spec | `docs/superpowers/specs/2026-05-02-v2-professional-upgrade-design.md` |
| V2 pipeline 实施 plan | `docs/superpowers/plans/2026-05-02-v2-professional-upgrade.md` |
| ExitSignal 出场判断器框架 | `signals/exit/`（基类 `base.py` + 子类 `fixed_hold.py` / `signal_driven.py`）|
| ExitSignal MVP 设计 spec | `docs/superpowers/specs/2026-05-11-exit-signal-mvp-design.md` |
| ExitSignal MVP 实施 plan | `docs/superpowers/plans/2026-05-11-exit-signal-mvp.md` |
| 内容计划账本（机器可读） | `docs/content-plan.yaml` |
| 内容计划详细规划（人类可读） | `docs/content-plan.md` |
| 项目实时状态 | `docs/cowork/PROJECT_STATE.md` |
| 项目知识库 | `docs/cowork/KNOWLEDGE.md` |
| Cowork 改动提议 | `docs/cowork/PROPOSALS.md` |
| 内容素材库（社媒钩子） | `docs/content-bank.md` |

---

## 7. 一句话总结

**Code 把数据做对，Cowork 把字写好；都不碰对方的核心代码与最终文案；改协作根基要走提议，不要直接动。**
