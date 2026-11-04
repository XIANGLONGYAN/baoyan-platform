---
description: 经济学实证论文 9 阶段标准工作流：选题 → 文献综述 → 数据收集 → 实证分析 → 论文写作 → 审查 → 字数管理 → 引用格式 → 版本归档
---

用户开始一篇新的经济学实证论文。按照这套 9 阶段标准工作流执行，不要临场发挥。

详细工作流文档存于 memory `feedback_econ_paper_workflow.md`（如果项目里有 `docs/WORKFLOW.md` 也一并参考）。

## 调用即执行

### Step 1 — 确认上下文（必问）

先问用户以下问题，不要自己假设：

```
1. 论文类型：课程论文 / 毕业论文 / 期刊投稿？
2. 字数范围 + 截止日期？
3. 主题状态：
   (a) 从零选题（我给你 5 个候选）
   (b) 已定主题（你告诉我）
   (c) 续写已有项目（在哪个目录？）
4. 引用格式：Harvard Manchester / APA 7 / AER 传统 / 其他？
5. 计量方法：你课程教过哪些（DID / IV / RDD / FE / 其他）？
6. 数据约束：必须公开数据？还是可以用机构访问？
7. 工具栈：R / Stata / Python？
```

如果用户说"按之前的"或"和上次一样"，默认用：
- Harvard Manchester 引用
- R + 公开数据
- 项目放 `~/Desktop/econ-papers/<paper-name>/`

### Step 2 — 建项目结构

```bash
mkdir -p ~/Desktop/econ-papers/<paper-name>/{Code,Data/{Raw,Intermediate,Clean},Results/{Tables,Figures,Logs},Paper/figs_png,Notes,docs}
```

如果之前的项目有 `docs/WORKFLOW.md`，复制一份过来作为参考。

### Step 3 — 走 9 个阶段

| # | 阶段 | 时长 | 产出 |
|---|------|------|------|
| 1 | **选题 + 计量设定** | 30 min | 5 候选选题对比表 → 锁定 → 计量框架 → 日历 |
| 2 | **文献综述** | 1-2 h | anchor paper PDF 提取 → critique paper 提取 → 5+ 篇相关文献笔记 → `Notes/lit_review.md` |
| 3 | **数据收集** | 1 h | 公开直链优先；hardcode anchor paper 附录的关键参数表；`Notes/DATA_ACQUISITION.md` 记录每个 URL |
| 4 | **实证分析** | 2-3 h | 6 个 R 脚本（00-05）+ 多 spec 静态 + event study + Callaway-Sant'Anna + 300 perm placebo + 异质性 |
| 5 | **论文写作** | 3-4 h | Markdown 源文件 + Pandoc → docx，IMRAD + 文献综述结构 |
| 6 | **多层审查** | 1 h | 内容审查（claesbackman 2-agent）+ 格式审查（oceangis checklist）+ 文献核实（WebSearch DOI/卷号）|
| 7 | **字数管理** | 30 min | 按章节字数 → 实质性扩充薄弱章节 → 不加水文 |
| 8 | **引用格式适配** | 30 min | 按学校手册/期刊要求改格式 |
| 9 | **版本归档** | — | `full_paper_v1.md` → `v9.md` 不覆盖；每版生成 `.docx` |

### Step 4 — 关键原则

- **选题**：从零 brainstorm 时 5 个候选必须满足 ① 数据 1 天能下完 ② 识别 3 天能跑通 ③ 有 anchor paper ④ MSc 可控 ⑤ R 包成熟
- **数据**：先 anchor PDF + grep 表，再公开直链（试 R 包硬编码 URL 绕过注册），最后才考虑机构访问
- **计量默认**：TWFE event study + region FE + country×round FE + Callaway-Sant'Anna robust + 300 perm placebo + 异质性（gender/urban/age）+ 外生冲击交互
- **Preferred spec 选择**：用 ex ante 标准（中位数 / 预注册 / 理论动机）；**绝不用 max |t|** —— 这是 p-hacking
- **写作**：Markdown → Pandoc，**别**直接写 LaTeX；不要双重编号（手动 # 1 + `--number-sections` 会变成 "1 1"）
- **审查**：3 层独立做 —— 内容（reviewer 找 OVB）+ 格式（漏引/连字符/双重编号）+ 文献核实（CrossRef DOI）
- **字数扩充**：每段加内容必须有数字、引用、机制、限制承认或具体未来方向之一；不准凑字
- **承认弱点**：把 reviewer 提出的最大批评主动写进 §6.4 Limitations，反而是高分技巧

### Step 5 — 偏离工作流的情形

- **毕业论文**（≥10,000 字）：扩展 §3（描述统计 + balance）、§4（形式化推导，如适用）、§5（子样本 + 机制）、§6（外部效度）、附录（全部 robustness）
- **简短 brief**（<3,000 字）：合并阶段 5-9 为一次编辑性 pass
- **非 DID 识别**（RDD / IV / RCT 复制）：阶段 4 改写；执行前问用户具体方法

## 项目文件结构（标准）

```
project/
├── Code/         # 6 个 R 脚本（00_setup, 01_clean, 02_distance, 03_main, 04_robust, 05_tables）
├── Data/         # Raw / Intermediate / Clean
├── Results/      # Tables (.csv/.tex), Figures (.pdf)
├── Notes/        # DATA_ACQUISITION.md, lit_review.md, anchor PDFs
├── Paper/        # full_paper_vN.md, vN.docx, reviews, references_verified.csv
└── docs/         # WORKFLOW.md（项目内详版）
```

## 单日 8 小时时间预算

30 min 选题 + 1.5 h 文献 + 1 h 数据 + 2.5 h 实证 + 2 h 初稿 + 1 h 审查 + 30 min 润色

承认收到调用，进 Step 1 确认上下文。
