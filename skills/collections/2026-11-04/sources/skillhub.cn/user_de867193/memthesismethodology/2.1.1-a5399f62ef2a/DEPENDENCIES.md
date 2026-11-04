# 📦 工具包依赖 Skill 清单（DEPENDENCIES.md）

> 本文件列出工具包各阶段**推荐安装的外部 Skill**，及安装方式。
>
> ⚠️ **重要提示**：这些 Skill 是"增强插件"，不是工具包本体。工具包本体（stages/ 卡片 + scripts/ 脚本）不需要他们也能跑基础流程；但装上后对应步骤会**更高效、更准确**（尤其：引用真实性检查、降重、PDF精读、外部评审）。
>
> **安装方式**（在有 skillhub / clawhub 的 AI 平台执行）：
> - `skillhub install <skill名>` （国内源优先）
> - 或用对应平台的技能商城搜索安装
>
> **🔍 一键自查装没装**：
> ```bash
> python scripts/check_skills.py              # 自动探测目录，列出每项装没装、装在哪
> python scripts/check_skills.py --required-only   # 只看🔴必装
> python scripts/check_skills.py --json       # 结构化输出（供自动化）
> ```
> 它会遍历 WorkBuddy / OpenClaw / Claude / Codex 等多个 skills 目录，**选「匹配到的依赖最多」的那个**，
> 并打印选择过程；匹配时读取各 skill 的 `SKILL.md` 声明名，所以
> 「目录名与声明名不一致」（如 `wzx-09__skillhub` 实为 `reference-verification`）也能正确认出。
> 退出码：0 = 必装齐全 / 1 = 有必装缺失 / 2 = 运行错误。

---

## 🧩 Skill 总览（按工具包步骤）

| Skill 名 | 版本 | 用到它的阶段卡 | 用途 | 优先级 |
|:--|:--:|:--|:--|:--:|
| `citation-verifier` | v0.1.0 | 01b / 02 | 逐条验证 DOI/URL/引文真实性 | 🔴 必装 |
| `reference-verification` | v1.0.0 | 01b / 11 / 24 | 整篇参考文献真伪核验 | 🔴 必装 |
| `paper-deweight-fd` | — | 12 | 降重 + 降 AI 率（80/20 改写）| 🔴 必装 |
| `paper-checker` | v1.0.0 | 12 / 11 | 论文查重 + AI 率检测（免 key）| 🟡 推荐 |
| `paudyyin-thesis-review-pro` | v2.0.0 | 24 | 学位论文智能评审（输出 Word）| 🟡 推荐 |
| `literature-review` | v1.2.0 | 02 | OpenAlex/Semantic Scholar/Crossref/PubMed 跨库检索 | 🟡 推荐 |
| `llm-paper-review-generator` | — | 02 | 批量 PDF → 中文精读总结（需 DeepSeek API）| 🟢 可选 |
| `pdf-parser-mineru` | — | 02 | PDF → Markdown/JSON 高级解析（MinerU，GPU佳）| 🟢 可选 |
| `data-cleaner` | — | 04 | Excel/CSV 数据清洗（去重/缺失/异常）| 🟡 推荐 |
| `leo-csv-stats-analyzer` | — | 05 | CSV 统计分析 + 自动生成统计报告 | 🟡 推荐 |
| `deep-research-pro` | — | 00 / 01 | 深度调研，多源综合带引用报告 | 🟢 可选 |

> ⚠️ **安装注意（重名 skill）**：平台同名 skill 常有多个命名空间（如 `literature-review` 至少 2 个）。`skillhub install <名>` 若提示多命名空间或装错版本，加 `--namespace <上游源>`（如 `@clawhub_root`），或按安装时的提示选择上游源。本文件是外部 skill 名的**唯一真源**，卡片不再各自重列。

---

## 🔴 必装（强烈建议，缺了核心检查做不实）

### 1. citation-verifier（引用单条真实性核验）
- **装**：`skillhub install citation-verifier`
- **用在哪**：`01b-选题确认与开题准备.md`（步骤6 引用检查）+ `02-文献调研.md`（引用核验）
- **干什么**：验证单条 DOI / URL / arXiv ID / PubMed ID / 引文字符串是否真实存在
- **为什么要**：AI 生成开题报告/论文时**最容易编造文献**，这个 skill 逐条验证，杜绝假引用

### 2. reference-verification（整篇参考文献核验）
- **装**：`skillhub install reference-verification`
- **用在哪**：`01b-选题确认与开题准备.md`（步骤6）+ `11-数据脱敏与评审材料.md` / `24-论文质量自检.md`
- **干什么**：系统性核验整篇论文/报告的所有参考文献真实性，自动解析文末文献列表
- **为什么要**：开题报告交付导师前，确保文献 100% 真实、引用准确、格式规范

### 3. paper-deweight-fd（降重核心）
- **装**：`skillhub install paper-deweight-fd`
- **用在哪**：`12-AIGC检测.md`（降重 + 降重后验证）
- **干什么**：同义词替换 + 句式变换 + 文献综述模板，降重复率 + 降 AI 率（80/20 改写，保护术语/数据/引用）
- **为什么要**：MEM 论文最后一关，不降重过不了查重（实战验证：可降到 ~9%）

---

## 🟡 推荐（装上更省心）

### 4. paper-checker（查重 + AI 率检测）
- **装**：`skillhub install paper-checker`
- **用在哪**：`12-AIGC检测.md`（本地可执行检测小节）+ `11-数据脱敏与评审材料.md`
- **干什么**：本地查重 + AI 率检测，生成标红报告，无需 API key；带可执行脚本，直接跑你的 docx/pdf/txt 文件即出报告（详见卡12「本地可执行检测」）
  - 脚本位置：**在 paper-checker 包内，不在本工具包内** —— `~/.openclaw/skills/paper-checker__skillhub/scripts/check_paper.py`（WorkBuddy 环境为 `~/.workbuddy/skills/paper-checker__skillhub/scripts/check_paper.py`）。用法见卡 12。
- **为什么要**：学校查重前先自查，避免提交后被标红

### 5. paudyyin-thesis-review-pro（外部评审）
- **装**：`skillhub install paudyyin-thesis-review-pro`
- **用在哪**：`24-论文质量自检.md`（外部双 agent 评审的"评审方"）
- **干什么**：基于13篇真实评审经验提炼的学位论文结构化评审，自动生成 Word 评审意见
- **为什么要**：工具包核心铁律"写手和评审用不同模型"，这个 skill 就是独立的"评审官"

### 6. literature-review（跨库文献检索）
- **装**：`skillhub install literature-review`
- **用在哪**：`02-文献调研.md`
- **干什么**：OpenAlex / Semantic Scholar / Crossref / PubMed 四库聚合检索
- **为什么要**：比单一源检索更全，英文文献覆盖更好
- **替代**：中文题录可让 **AI 直接联网搜**（把 `cnki` / `万方` 写进查询串，**不用校园网**）；`toby-baidu-scholar-search` 也可；`academic-search-zh` **只出检索式、不代检**（知网那一步要你自己连校园网做）；`cnki-advanced-search` 平台已无，不要装

### 7. data-cleaner（数据清洗）
- **装**：`skillhub install data-cleaner`
- **用在哪**：`04-数据清洗.md`（数据清洗）
- **干什么**：Excel/CSV 去重、缺失值填补、格式标准化、异常值检测、批量处理
- **为什么要**：论文数据必须干净，直接决定分析质量

### 8. leo-csv-stats-analyzer（CSV 统计分析）
- **装**：`skillhub install leo-csv-stats-analyzer`
- **用在哪**：`05-数据计算.md`（统计分析）
- **干什么**：CSV 行列/列名 + 数值列基本统计（scipy 就绪），自动生成统计分析报告
- **为什么要**：数据分析后快速验证统计结果是否合理，避免计算错误

---

## 🟢 可选（进阶用）

### 9. llm-paper-review-generator（批量精读）
- **装**：`skillhub install llm-paper-review-generator`
- **用在哪**：`02-文献调研.md`
- **干什么**：批量 PDF → 中文精读总结报告
- **注意**：需配置 DeepSeek API key

### 10. pdf-parser-mineru（高级 PDF 解析）
- **装**：`skillhub install pdf-parser-mineru`
- **用在哪**：`02-文献调研.md`
- **干什么**：PDF → Markdown/JSON（MinerU）
- **注意**：有 GPU 效果更佳；无 GPU 可用内置 `scripts/vendor/pdf_parser.py` 备用方案

### 11. deep-research-pro（深度调研）
- **装**：`skillhub install deep-research-pro`
- **用在哪**：`00-开题技术路线图与可行性.md` + `01-选题开题.md`
- **干什么**：多源搜索 + 综合发现 + 带引用报告（无需 key）

---

## ✅ 已内嵌/已有，无需装

以下能力工具包已内置脚本或你本机已有，**不用重复安装**：

| 能力 | 说明 |
|:--|:--|
| 中文文献检索 | **AI 联网搜**（查询串带 `cnki` / `万方`，**不需校园网**）；`academic-search-zh`（**只出检索式**、不代检）、`toby-baidu-scholar-search`（已有）|
| 综述写作 | `literature-review-writing-assistant`（已有）|
| 去 AI 味 | `humanizer-academic-zh`（已有）|
| 排版 | `paper-formatting`（已有）+ 内置 `scripts/fallback/format_paper.py` |
| 公式插入 | WorkBuddy 内置 `doc_insert_math`（LaTeX → OMML 原生可编辑公式）；其他平台用手工公式或 LaTeX 工具 |
| 出图 | `chart-image` / `matplotlib`（已有）+ `scripts/fallback/plot_templates.py` |
| 引用格式化 | `citation-verifier`（已有）+ 内置 GB/T 7714 规范 |
| 降重备用方案 | 内置 `bundled/降重/` 三模块（不装 paper-deweight-fd 也能用）|
| PDF 备用方案解析 | 内置 `scripts/vendor/pdf_parser.py` |
| 文献搜索备用方案 | 内置 `scripts/vendor/lit_search.py` |

---

## 🔁 Path A / Path B 对照（有 skill 就用 skill，没装就用内置脚本）

> 原在 `SKILL.md` 的「内嵌技能索引」表，v1.0.16 迁到此处（依赖类信息统一放本文件）。
>
> **怎么用**：每个环节先看 Path A —— 装了对应 skill 就让它干（质量更好）；
> 没装也不卡住，走 Path B 的内置脚本或内置规则。**两者产出都要人工复核**。

| 功能 | Path A（有 skill 就用） | Path B（没 skill 的兜底） |
|:--|:--|:--|
| 文献搜索 | `literature-review` | `scripts/fallback/literature_search.py` |
| 引文格式化 | `citation-verifier` | 内嵌 GB/T 7714；模糊标题配准可用 `scripts/vendor/run.py`（需 rapidfuzz/bs4）|
| PDF 解析 | `pdf-parser-mineru` | `scripts/vendor/pdf_parser.py` |
| 模拟人工语言润色 | `humanizer-academic-zh` | 卡08 的 9 条规则 |
| 数据清洗 | `data-cleaner` + 卡13 | pandas 直接处理 |
| 排版 | `paper-formatting` | `scripts/fallback/format_paper.py` + `bundled/Word生成规范.md` |
| **格式核查** | — | `scripts/fallback/check_format.py`（前置部分 / 编号 / 公式 / 三线表 / 页边距，仅需 python-docx）|
| **数字一致性核对** | — | `scripts/fallback/check_consistency.py`（同一数字跨章节比对、表格勾稽、结论追溯，纯标准库）|
| **分析前假设检查** | — | `scripts/fallback/assumption_checks.py`（缺失 / 偏度峰度 / 异常值双标 / 方差比 / VIF / 样本量门槛，纯标准库）|
| **方法适用性自查** | — | `scripts/fallback/method_fit_check.py`（按数据规模与类型输出「可支撑 / 不建议」的方法清单，纯标准库）|
| **方法执行链（5 个：4 L3 + 1 L2）** | — | `fallback/{fsqca,bertopic,did,process_mining,system_dynamics}_template.py`（均纯标准库，见卡05「新方法专用流程」）|
| **中文分词领域词表** | — | `scripts/fallback/lexicon_mem.txt`（500+ 管理/工程/生产词；主题挖掘必配，`--lexicon` 可换自己的词表）|
| **行业专属图表（16 类）** | `chart-image` | `scripts/fallback/industry_charts.py`（X̄-R 控制图**含八条判异准则** / 过程能力 Cp·Cpk·Pp·Ppk**含非参数 Cnp·Cnpk 与 Box-Cox** / 计数型 p·np·c·u·z / **MSA·GR&R** / Pareto**含多期对比** / S 曲线 / 甘特 / IPA / 雷达 / 燃尽图 / 运行图 / 趋势线；纯标准库输出矢量 SVG）|
| **行业适配路线自查** | — | `scripts/fallback/industry_route_check.py`（输入「行业 + 论文正文」，8 项检查列出该有却缺的条目；支持 .md/.txt/.docx，纯标准库）|
| **离线题录检索（610 篇 MEM 论文）** | — | `scripts/fallback/paper_index_search.py` + `references/MEM论文题录索引.csv`（**无需联网、无需账号、纯标准库**——选题/综述前先跑它，命中不足再转上面的检索类 skill。`--assess "<完整题目>"` 可做**选题体检**：拆概念、报各概念命中数、列出交叉为 0 的空白组合、排出可对标先例）|
| 通用图表 | `chart-image` | `scripts/fallback/plot_templates.py`（需 matplotlib）|
| 信效度分析 | `leo-csv-stats-analyzer` | `references/统计方法速查.md` 的 Python 模板 |
| 统计分析 | — | `scripts/fallback/` 下的 5 个 Python 模板脚本 |
| Word 产出 | 自包含 `bundled/Word生成规范.md` + `format_paper.py` | `skillhub install word-docx`（可选）|
| PPT 产出 | `pptx-master`（svg_to_pptx）/ `powerpoint-pptx` | python-pptx |
| PPT 进阶（可选） | `skillhub install html-ppt-generator`（未自包含）| — |
| 降重 | 自包含 `bundled/降重/` 三模块 | `skillhub install paper-deweight-fd`（可选交互）|
| 外部评审 | `paudyyin-thesis-review-pro` / `thesis-review` | `paper-checker` |

---

## 🆕 补充依赖（卡片在用，需补装/确认）

以下 skill 在阶段卡中被引用，但非工具包自带，需按平台安装或确认已存在：

| Skill | 用到它的阶段卡 | 用途 | 优先级 |
|:--|:--|:--|:--:| 
| `cognitive-tools` | 卡04/06/16（逻辑推敲/三检查） | 逻辑谬误排查、论证结构、三段论审查 | 🟡 推荐 |
| `thinking-framework` | 卡04/06/16（逻辑推敲/三检查） | 结构统筹、研究规划、多目标规划 | 🟡 推荐 |
| `academic-search-zh` | 卡16 + 卡01/02 | 中文文献**检索式生成**（⚠️ 不代检；知网那一步要你自己在校园网里做） | 🟡 推荐 |
| `pptx-master` | 卡07/18（PPT 产出） | svg_to_pptx / python-pptx 生成 PPT | 🟡 推荐 |
| `powerpoint-pptx` | 卡07/18（PPT 产出） | PPTX 图表/布局/模板 | 🟡 推荐 |
| `word-docx` | 卡07（Word 产出） | docx 生成/排版 | 🟡 推荐 |
| `md2docx` | 卡16 文档转换 | Markdown → docx 工具链 | 🟢 可选 |
| `paper-polish` | 卡08/14（评审/润色） | 论文润色 | 🟢 可选 |
| `thesis-review` | 卡08/14（评审） | 论文评审 | 🟢 可选 |

> ⚠️ 安装指引：`cognitive-tools`/`thinking-framework`/`academic-search-zh` 若 skillhub 搜不到，可按其目录名在工作区 `skills/` 下放置或从对应平台技能市场搜索；`pptx-master`/`powerpoint-pptx`/`word-docx` 见卡18 方案A/B 说明。
>
> ✅ **不装也有兜底（Path B）**：逻辑推敲（步骤 04）与三检查（步骤 06）在 `stages/01b-选题确认与开题准备.md` 里都给了**纯提示词模板** —— 直接复制提示词让 AI 跑，效果略简但流程不断。`cognitive-tools`/`thinking-framework` 属于「装了更省心」，不是硬门槛。

---

## 🌟 推荐补充（基于 Auto-Research-Skills 仓库评估）

> 以下 4 个 skill 从 `brycewang-stanford/Auto-Research-Skills` 仓库（3,433 skills / 87 仓库）筛选，**本工具包未内嵌，需同学根据需求自取**。`skillhub` 国内源未收录，需从 GitHub 源获取（`git clone` 或 `clawhub` 公有注册表检索同名仓库）。
> 背景：仓库是 brycewang-stanford 主导的「自动化科研 skill 精选合集」，覆盖从选题 → 写作 → 评审 → 定稿 完整流水线。MEM 论文工具包与其中部分 skill 高度互补（详见 https://github.com/brycewang-stanford/Auto-Research-Skills）。

### R1. Stars-OC/thesis-creator（中文论文写作 + 降 AIGC/降重）

- **GitHub**：https://github.com/Stars-OC/thesis-creator
- **⭐**：~191
- **技术栈**：Claude Code · Python
- **能做什么**：**中文论文写作 skill**，含内容生成、ER 图、流程图生成；本科论文降 AIGC / 降重优化
- **补哪个步骤**：步骤 13 正文章节辅导 + 步骤 20 降重辅导
- **为什么推荐**：与工具包目标用户（中文 MEM 论文）高度匹配；社区中文作品；提供 `humanizer-academic-zh`/`paper-deweight-fd` 之外的“中文写作 + 降重”补充能力
- **风险信号**：⭐ 较低（191⭐），作者活跃度需进一步观察；偏“本科论文”描述，需验证是否适配硕士论文
- **优先级**：🟡 推荐（先小任务测试：用一段引言/一页试装后体验）
- **装方法**：`git clone https://github.com/Stars-OC/thesis-creator.git ~/.openclaw/workspace/skills/thesis-creator/`

### R2. andrehuang/research-companion（战略型选题评估）

- **GitHub**：https://github.com/andrehuang/research-companion
- **⭐**：~665
- **技术栈**：Claude Code
- **能做什么**：**战略型科研思考智能体**——选题评估、项目分诊、头脑风暴
- **补哪个步骤**：步骤 00 定选题 + 步骤 01 选题确认
- **为什么推荐**：工具包卡 01 已做“行业 → 痛点 → 选题”引导，但**缺战略评估维度**（这个选题值不值得做？创新性如何？）。本 skill 填补“值不值得做”的评估缺口
- **风险信号**：英文为主，中文 MEM 同学需结合中文背景使用；⭐ 较高但实测需看
- **优先级**：🟡 推荐（步骤 00-01 战略评估补充）
- **装方法**：`git clone https://github.com/andrehuang/research-companion.git ~/.openclaw/workspace/skills/research-companion/`

### R3. lishix520/academic-paper-skills（系统化论文规划与写作框架）

- **GitHub**：https://github.com/lishix520/academic-paper-skills
- **⭐**：~768
- **技术栈**：Claude Code · Python
- **能做什么**：**系统化学术论文规划与写作框架**（从选题到全文的阶段化指导）
- **补哪个步骤**：步骤 03 目录框架 + 步骤 13 正文撰写
- **为什么推荐**：⭐ 较高（中文社区作品）；与工具包“28 步体系”思路相近，可提供互补的“论文规划”视角
- **风险信号**：未见直接 demo，需小任务测试
- **优先级**：🟡 推荐（先小任务测试：用卡 03 选题测试其规划能力）
- **装方法**：`git clone https://github.com/lishix520/academic-paper-skills.git ~/.openclaw/workspace/skills/academic-paper-skills/`

### R4. SNL-UCSB/paper-writing-skill（5 阶段写作流水线）

- **GitHub**：https://github.com/SNL-UCSB/paper-writing-skill
- **⭐**：~106
- **技术栈**：Claude Code · Shell
- **能做什么**：**实战编辑原则 + 5 阶段写作流水线**（Brainstorm → Draft 0 → Evaluate → Write → Compress）
- **补哪个步骤**：步骤 13 正文撰写
- **为什么推荐**：与卡 07 正文撰写高度互补——卡 07 给章节结构，本 skill 给“5 阶段流水线”操作（从创意到成文的完整路径）
- **风险信号**：⭐ 较低；英文为主
- **优先级**：🟡 推荐（卡 07 进阶方法库）
- **装方法**：`git clone https://github.com/SNL-UCSB/paper-writing-skill.git ~/.openclaw/workspace/skills/paper-writing-skill/`

### 🧠 补充依赖、推荐补充 vs 工具包已有依赖的区分

| 类别 | 含义 |
|:--|:--|
| 🔴 必装 | 工具包卡里**直接引用**的，缺了核心检查做不实（如 citation-verifier） |
| 🟡 推荐（装上更省心） | 工具包卡里**会调用**的，工具包可玩但装了更准（如 paper-checker） |
| 🟢 可选 | 工具包卡里**不强制调用**，只是补全能力（如 deep-research-pro） |
| 🆕 补充依赖 | 工具包卡里**在用但原清单漏记**的（如 cognitive-tools） |
| **🌟 推荐补充（本节）** | **本工具包未引用、但价值高、可按需补充**（本节 4 个） |

### ⚠️ 安装注意事项

1. **不要一次全装**：4 个 skill 同时装会增加上下文负担且可能名冲突，先装 1-2 个验证质量
2. **从 GitHub 源装**：上述 4 个 skill 都不在 `skillhub` 国内源，需 `git clone` 到 `~/.openclaw/workspace/skills/<name>/`；或走 `clawhub` 公有注册表同名仓库检索
3. **小任务测试**：装后用真实小任务验证（如用 R1 试写一段引言，用 R2 评估一个选题），不要一口气引入全流程
4. **同名冲突**：Auto-Research-Skills 仓库 README 明确提示“同名 skill 在不同集合可能指不同内容”，需查看 `catalog/collisions.json`（仓库内）
5. **使用场景**：仅当你发现工具包某一步骡“不够用”时再装补充 skill，不要提前以防“装了一堆”反干扰

---

## 🔄 安装顺序建议

**第 1 批（开题前装好）**：citation-verifier、reference-verification → 保证开题报告引用真实
**第 2 批（写正文前后）**：paper-checker、paudyyin-thesis-review-pro、data-cleaner
**第 3 批（定稿前）**：paper-deweight-fd → 降重关
**随时可装**：literature-review、llm-paper-review-generator、pdf-parser-mineru、deep-research-pro
