# 仓库分析结果解读

> 服务于 SKILL.md 阶段 1–2。`scripts/analyze_repo.py` 产出的 JSON 是简历里所有数字的唯一出处，读错字段就等于编数字。

## 运行

```bash
mkdir -p output
python3 <skill_dir>/scripts/analyze_repo.py <路径或URL> \
    --out output/repo_analysis.json \
    --me "<git 姓名或邮箱>"
```

| 参数 | 说明 |
|------|------|
| `target` | 本地路径，或 `https://` / `git@` / `ssh://` 开头的仓库地址 |
| `--out` | 完整 JSON 落盘路径；不给则只打摘要 |
| `--me` | **重要**。用户的 git 姓名或邮箱，用于算个人贡献占比 |
| `--json` | 把完整 JSON 打到 stdout（一般不需要，读文件更省 token） |
| `--depth N` | 浅克隆。**会截断提交历史导致 git 统计失真**，除非仓库极大否则别用 |
| `--keep-clone` | 保留临时克隆目录，便于后续读具体代码文件 |

stdout 是紧凑摘要，**先读摘要**；要引用细节再读 JSON 对应字段。

私有仓库：`https://<TOKEN>@github.com/用户/仓库.git`。脚本会把 token 替换成 `***` 才写进 JSON 与日志。

> 阶段 6 出面试题需要读具体代码，那时加 `--keep-clone`，或让用户本地 clone 后用本地路径。

---

## JSON 结构

```
repo          仓库名与来源（token 已脱敏）
code          代码量统计
  ├ total_code_lines    非空源码行数（已排除依赖/产物/生成物/配置文件）
  ├ counts              各类文件计数
  ├ languages[]         语言 → 文件数 / 行数 / 占比
  ├ top_level_dirs[]    顶层目录 → 文件数 / 代码行数
  ├ largest_files[]     最大的 15 个源码文件
  └ max_dir_depth       目录最大深度
dependencies  各依赖清单 → 生态 / 直接依赖 / 开发依赖 / 版本 / 额外信息
quality       工程质量信号
  ├ signals             CI/容器化/代码规范/静态类型/... → 命中的标志文件
  ├ test_files          测试文件数
  ├ test_file_ratio     测试文件占源码文件的百分比
  └ typescript_share    TS 行数 /(TS+JS 行数)
git           提交历史
  ├ total_commits, contributors, authors[]
  ├ active_months, first_commit, last_commit
  ├ merge_commits, tags
  └ my_contribution     --me 命中时的个人贡献
entrypoints   识别到的入口文件与 npm scripts
```

---

## 字段 → 简历表述 映射

| JSON 字段 | 可以这么写 | **不能**由此推断 |
|-----------|-----------|----------------|
| `code.total_code_lines` | 非空代码 15,432 行（git 仓库统计） | 工作量、耗时、难度 |
| `code.languages[].share` | TypeScript 占项目代码 92% | 语言熟练度 |
| `code.top_level_dirs` | 划分 api / ui / shared 三个模块 | 「微服务架构」——目录 ≠ 服务 |
| `code.largest_files` | 核心模块是 `src/api/order.ts`（1,204 行） | 单文件大 = 写得好（往往相反） |
| `dependencies[].deps` | 基于 React 18 + Redux Toolkit + Express | 「精通」这些库 |
| `dependencies[].extra.configured_tools` | 配置 ruff / mypy / pytest / tox 工具链 | 覆盖率数字 |
| `quality.signals["CI/CD"]` | 配置 GitHub Actions 做持续集成 | CI 里跑了什么（要去读 workflow 文件） |
| `quality.test_files` | 测试文件 46 个 | 测试覆盖率（见下方陷阱） |
| `quality.typescript_share` | TypeScript 覆盖 92%，仅剩配置脚本为 JS | 类型严格程度（要看 tsconfig 的 strict） |
| `git.total_commits` | 累计 287 次提交 | 代码质量 |
| `git.active_months` | 持续迭代 11 个月 | 全职投入 11 个月 |
| `git.my_contribution.commit_share` | 我的提交占全仓 68%，贡献者中排名第 1 | 「主导」——需用户确认真实角色 |
| `git.contributors` | 5 人协作开发 | 团队规模（要去掉 bot，且贡献者 ≠ 团队成员） |
| `git.merge_commits` | 见下方陷阱 | PR 数量 |

---

## 六个数据陷阱

### 1. `git` 增删行数 ≠ 代码行数

`authors[].insertions` 是 git 统计的**全部文件**新增行，包含 JSON、YAML、锁文件、Markdown，也包含反复重写同一文件的累加。
`code.total_code_lines` 才是当前快照下的非空源码行数。

```
✓ 非空代码 15,432 行            ← 用 code.total_code_lines
✓ 累计新增 23,891 行、删除 8,459 行  ← 用 git insertions/deletions，且要说明是累计
✗ 写了 23,891 行代码             ← 把累计增量说成代码量
```

### 2. `merge_commits` ≠ PR 数量

- 用 squash merge 的仓库，`merge_commits` 可能是 **0**，但 PR 一堆
- 本地 `git merge` 也计入，与 PR 无关
- 所以它只能当**下限的粗略参考**，不能直接写成 PR 数

PR 数要么让用户去 GitHub 主页数，要么不写。

### 3. `test_file_ratio` ≠ 测试覆盖率

它是**测试文件数 / 源码文件数**，跟行覆盖率没有关系。

```
✓ 测试文件 46 个，占源码文件 58%
✗ 测试覆盖率 58%
```

真覆盖率要跑 `pytest --cov` / `jest --coverage` 才有。用户提供了就用，没有就只写文件数。

### 4. 单人仓库的 100% 占比不是亮点

个人项目里 `commit_share = 100%` 是必然的，写出来反而暴露这是单人项目。
单人项目的正确写法是强调「从 0 到 1 独立完成」+ 规模数据，不必强调占比。

占比在**多人仓库**里才有价值（证明你是主要贡献者）。

### 5. `contributors` 含机器人

dependabot、renovate、github-actions[bot] 都会计入。写团队规模前先看 `authors[]` 名单，剔掉 bot，并跟用户核对真实团队人数。

### 6. `active_months` 是「有提交的月份数」

不是项目持续时长，也不代表全职投入。断断续续提交 11 个月，`active_months` 也是 11。
写成「持续迭代 11 个月」可以，写成「11 个月全职开发」不行。

---

## 小仓库怎么办

代码量低于 2000 行、提交数低于 50 的项目，硬堆数字只会显得单薄。换个抓手：

- **技术选择的理由**：为什么用 A 不用 B，取舍是什么
- **踩过的具体坑**：怎么定位的，根因是什么
- **工程习惯**：`quality.signals` 里有 CI / 类型 / 规范配置的话，说明有工程意识，这在校招里是加分项
- **代码本身**：让面试官看得到的干净结构、清晰命名、合理抽象

这些都是真实能力证据，而且面试官更愿意聊——因为能聊出深度。

---

## 多仓库合并

每个仓库单独跑一次：

```bash
python3 scripts/analyze_repo.py ~/code/proj-a --out output/repo_analysis_proj-a.json --me alice
python3 scripts/analyze_repo.py ~/code/proj-b --out output/repo_analysis_proj-b.json --me alice
```

合并时注意：

- **代码行数不要相加**当成「我写了 N 行代码」，分项目分别写
- 技术栈取并集，但要标明各技术在哪个项目用过
- 项目顺序按阶段 4 的匹配度排，不按时间排
