---
name: all-courseware
slug: all-courseware
displayName: 全课件
version: 1.0.0
summary: 收录 GitHub 全网课件（PPT/PPTX）资源的分级索引库：按学段学科检索、定位到具体 PPT 文件、单文件下载或多文件批量拉取。
description: |
  GitHub 全网课件（PPT 资源）检索与取用技能。数据由 GitHub Search API 多轮关键词扫取 +
  Git Trees API 逐仓核验蒸馏而成，只保留真实含有 .ppt/.pptx 文件的仓库，
  覆盖高校课程共享库、中小学课件、医学/工科/经管专业课、党建思政、PPT 模板等。

  何时使用：
  - 用户要找课件、PPT、讲义、幻灯片、上课用的演示文稿，且希望直接拿到文件而不是自己找。
  - 用户要按学科/学段/主题定位资源：如「操作系统 课件」「高一物理 PPT」「党课 课件」
    「解剖学 讲义」「数据结构 幻灯片」「论文答辩模板」。
  - 用户要批量收集某门课/某学校/某学院的全套课件，或需要一个可下载的 PPT 资源清单。
  - 触发词：课件、PPT、ppt、pptx、幻灯片、讲义、教学演示、公开课、说课、微课、教案配套、
    课程资料、lecture slides、course slides、slides、deck。

  核心能力：
  - 离线分级检索：仓库名/分类/描述/标签/文件路径五路打分，多词 AND，相关度排序。
  - 文件级定位：直接给出仓库内 PPT 的**完整路径与文件大小**，不必先 clone。
  - 取用三步：files 看清单 → link 拿下载地址 → fetch 下载（官方源 + 镜像自动降级）；
    支持 --all 按关键词批量下载并限制总量。
  - 分类浏览：6 个一级 / 19 个二级分类，覆盖 K12 各学科、高校各专业、职业教育与模板工具。

  使用流程：find 定位候选 → repo 看仓库详情 → files 选文件 → fetch 下载。
  命令入口：python3 scripts/ck.py <子命令>。
  自检：python3 scripts/ck.py selftest。
agent_created: true
license: MIT
---

# 全课件 —— GitHub 课件/PPT 资源检索库

一句话：**把「GitHub 上哪里有课件」变成「第几个仓库、哪个路径、多大、怎么下」。**

## 数据是什么

- 来源：GitHub 全站仓库检索（仓库名/描述/README/topic 多路命中）+ 逐仓文件树核验。
- 口径：**只收录真实含有 `.ppt/.pptx/.pps/.odp` 等演示文件的仓库**，空壳与纯代码仓库全部剔除。
- 每条仓库记录含：分类、学段、星数、推送时间、PPT 数量与总体积、PDF 讲义数、主要目录、
  以及 PPT 文件的**完整路径 + 字节数**。
- 数据快照日期、总量与分类分布：`python3 scripts/ck.py stats`（这是唯一权威数字来源，
  README 里的数字可能滞后）。

## 命令

| 命令 | 用途 | 典型用法 |
|---|---|---|
| `find` | 关键词检索仓库 | `find 操作系统 --top 10` |
| `browse` | 分类浏览（一级 → 二级 → 仓库） | `browse` / `browse 高等教育` / `browse 高等教育 计算机与人工智能` |
| `repos` | 按分类/排序列出仓库 | `repos --cat 医学 --sort ppt` |
| `repo` | 单仓详情（规模、目录、大文件） | `repo 507` 或 `repo owner/name` |
| `files` | 列仓库内文件（可按扩展名/关键词过滤） | `files 507 --grep 实验 --ext pptx` |
| `link` | 生成网页/原始/镜像下载链接 | `link 507 "课件/ch1.ppt"` |
| `fetch` | 下载单文件或批量 | `fetch 507 "课件/ch1.ppt" -o ~/课件` |
| `tree` | 联网取实时全量文件树（结果缓存） | `tree 507 --limit 100` |
| `stats` | 全库统计 | `stats` |

`<#序号>` 与 `owner/name` 可以互换；只给仓库名（如 `OpenWHU`）也能唯一定位。

## 五步工作流

```bash
# 1. 找方向：先看全库长什么样
python3 scripts/ck.py stats

# 2. 定位候选仓库
python3 scripts/ck.py find 线性代数 --top 10

# 3. 看仓库详情（PPT 数量、体积、主要目录、最大的几个文件）
python3 scripts/ck.py repo 42

# 4. 挑文件（按关键词过滤，避免一次列几千条）
python3 scripts/ck.py files 42 --grep 矩阵 --ext pptx

# 5. 下载（默认落到当前目录；-o 指定目录）
python3 scripts/ck.py fetch 42 "线性代数/第3章 矩阵的秩.pptx" -o ~/下载/课件
```

**批量取某门课的全套课件**：

```bash
python3 scripts/ck.py fetch 42 --all --match 线性代数 --max-mb 200 -o ~/下载/线代
```

`--all` 会按体积从小到大挑，累计不超过 `--max-mb`（默认 100MB），并逐个报出下载结果。

## 检索技巧

- **多词 AND**：`find 同济 高等数学` 只返回同时命中的仓库；词越具体越准。
- **中文关键词直接可用**：分类名、课程名、教材版本（人教版/苏教版）都已进索引。
- **找不到就降级**：先 `find <学科>`，再用 `browse <一级分类>` 扫一遍同类仓库。
- **仓库级命中不等于文件级命中**：大合集仓库（几千个 PPT）用 `files --grep` 过滤，
  比逐个 `repo` 翻要快得多。
- **`--live`**：本快照已随包索引全部 22,235 条 PPT 路径，离线即可查全；
  `--live` 用于取上游仓库**最新**文件树（仓库更新、新增课件、路径改名），
  GitHub 匿名 API 限 60 次/小时，设置 `GITHUB_TOKEN` 可提升到 5000 次/小时。

## 下载通道与失败处理

1. 官方源 `raw.githubusercontent.com`；
2. 镜像 `gh-proxy.com`（官方源被墙/超时时自动降级）；
3. 单文件 >1KB 才认作有效响应（防止把 404 错误页当文件存下来）；
4. 两个通道都失败会明确报错，并可用 `link` 命令拿到地址自行用浏览器下载。

大文件（几十 MB 的 PPT）在弱网下可能超时，`fetch` 会逐个报出通道失败原因，
重试或换 `--channel proxy` 单独走镜像。

## 分类体系

一级分类定义为：基础教育、高等教育、综合课件库、职业教育、思政与通识、教师发展、
模板与工具、其他（本快照实际有数据的是 6 类、19 个二级分类，以 `stats` / `browse` 为准）。
二级分类按学科/职能细分（如「高等教育 / 计算机与人工智能」「模板与工具 / PPT 模板与主题」）。

分类是**启发式判定**（依据仓库名、描述、目录名、文件路径、检索命中词加权），
一个仓库可能同时含多个学科的课件，因此每条记录还带 `alt` 次要分类 —— `find` 会用它补充召回，
`browse` 只按主分类展示（避免重复计数）。判定规则与可信度见
`references/distillation.md`。

## 局限（务必先读）

- **只索引位置，不托管内容**。技能包内没有任何课件文件本体，只有路径与元数据；
  原始课件版权归各 GitHub 仓库作者。本技能不打包、不再分发课件原件。
- **链接会失效**：仓库改名、删库、转私有都会导致下载失败；核验时间见 `stats` 的数据快照。
- 少数仓库用 Git LFS 或子模块存 PPT，`fetch` 拿到的是指针文件（几 KB），此时用 `link`
  打开仓库页手动下载。
- 分类是机器判定，允许有误；以 `desc` 与 `dirs` 判断是否对口更可靠。
- 同一门课在不同学校的仓库里可能有重复课件，去重请按文件名自行处理。

## 维护

数据重建（上游更新或补充新仓库后）：

```bash
python3 scripts/build_catalog.py --src verified.json --out data --cap-paths 5000
```

采集与分类脚本随包提供（`scripts/search.py` / `scripts/verify.py` / `scripts/classify.py`），
其中 `verify.py` 需要 GitHub 令牌（`gh auth login` 或设置 `GITHUB_TOKEN`）。
