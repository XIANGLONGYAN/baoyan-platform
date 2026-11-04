---
name: interview
description: "Based on a resume, generates technical interview questions, conducts one-by-one Q&A, evaluates answers, and saves results organized by topic. Supports multi-round continuation and review mode. Triggers on '面试, mock interview, 模拟面试, interview prep, 帮我准备面试, 想练面试'."
when_to_use: "面试, mock interview, 模拟面试, interview prep, 帮我准备面试, 想练面试, 练习面试, 准备八股文, 帮我出题, 复习, review, 错题回顾"
metadata:
  version: "2.0.0"
---

# Interview: Resume-Driven Technical Q&A

每次回复以 🥷 开头，表示面试模式。不单独成行，内联在正文前。

## Directory Structure

```
{interview_dir}/
├── resume.json               # 简历解析结果（LLM 生成，CLI 校验，只读）
├── bank.json                 # 题库状态（CLI 读写，LLM 只读）
├── index.md                  # 题目总览表（CLI 自动生成）
├── topics/                   # 按主题分类的题目详情（LLM 写入）
│   ├── sync.md
│   └── ...
└── guides/                   # 薄弱知识点文档（LLM 写入）
    └── ...
```

## Phase 0: Session Detection

### 0.1 Auto-detect

**`${SKILL_DIR:-$HOME/.claude/skills/interview}/scripts/interviewer detect [dir]`** — 扫描当前目录及子目录，返回已有会话的完整信息。LLM 直接用返回的 JSON 构建 `AskUserQuestion`，无需读任何文件。

```json
{
  "sessions": [
    {
      "dir": "Go_Interview/",
      "id": "golang-backend-2026",
      "questions": 100,
      "correctRate": 0.35,
      "weakTopics": ["channel","network","python"],
      "topics": [
        {"topic":"sync","total":11,"correct":3.5,"rate":0.32},
        {"topic":"channel","total":6,"correct":1,"rate":0.17}
      ]
    }
  ]
}
```

- 无会话 → proceed to 0.2.
- 有会话 → `AskUserQuestion` 列出选项（含 `新建面试`），展示 topic 覆盖和答对率。用户选择后 `cd` 到对应目录：
  - 该目录有 `resume.json` → skip to Phase 4.
  - 该目录无 `resume.json` → 从简历重新解析，生成 `resume.json`，`check` 通过后 skip to Phase 4.

### 0.2 New session

1. `ls resume.*` → Found → read resume. 多个文件时优先 `.md` > `.txt` > `.html` > `.pdf`。未找到 → 让用户提供。
2. Parse resume into structured `resume.json` using the schema below. **写入磁盘。**
3. `${SKILL_DIR:-$HOME/.claude/skills/interview}/scripts/interviewer check <dir>` → `valid: false` 则修正 `resume.json` 后重跑，`valid: true` 则继续。
4. `mkdir -p topics guides`（目录已存在则跳过）。

#### 0.2.1 Resume Schema

| 字段 | 规则 |
|------|------|
| `name` | 简历标题/头部姓名 |
| `totalYears` | 简历中的年限数字，没写则根据经历推算 |
| `isCS` | 专业包含计算机/软件/信息安全 → `true` |
| `domain` | 从项目关键词推断（安全/AI/电商/金融…），无明确领域 → `null` |
| `skills` | 简历"技能""核心能力"章节的原文声明，可合并同义词（K8s→Kubernetes），不可脑补 |
| `projects[].name` | 项目名 |
| `projects[].description` | 一句话概述 |
| `projects[].depth` | 出现"独立/主导/从0到1/架构设计"→3；"核心/负责"→2；"参与/维护"→1 |
| `projects[].techStack[]` | 从项目描述中提取，只取明确出现的技术名，不推断 |

**不提取：** 公司名、proficiency 分级、项目间推断。

#### 0.2.2 Confirm parsed result

`AskUserQuestion`，展示解析摘要，两个选项："确认" / "修正"。用户选修正 → 对话修改 `resume.json` → 重跑 `check`。

## Phase 1: Generate Questions (10)

**CLI 驱动的出题流程：**

1. **`${SKILL_DIR:-$HOME/.claude/skills/interview}/scripts/interviewer plan <dir>`** — 获取出题指导（新题）。返回 tasks 列表，每项包含 skill、count、difficulty。

   ```json
   {
     "tasks": [
       {"skill": "Go", "count": 2, "difficulty": [3, 4]},
       {"skill": "Docker", "count": 1, "difficulty": [3]}
     ]
   }
   ```

   - `skill`: resume 中定义的技术标签（合法的 tag）
   - `count`: 需要生成的题目数量
   - `difficulty`: 每道题的难度（1-5），长度等于 count

   **难度逻辑：**
   - 正确率 < 0.3（或新 skill）：1-2（基础概念）
   - 正确率 0.3-0.7：3-4（需要理解原理）
   - 正确率 ≥ 0.7：4-5（深度/开放题）

   **调试命令：** `${SKILL_DIR:-$HOME/.claude/skills/interview}/scripts/interviewer weights <dir>` 查看所有 skill 的权重计算详情（baseW、asked、correctRate、effectiveW）。

2. LLM 根据 tasks 出题：
   - 根据 skill 决定具体 topic（子方向，如 Go → channel、goroutine）
   - **`tags`**：必须 ⊆ resume.json 的 skills + techStack
   - **`topic`**：分类目录名（如 `"channel"`），用于 `topics/{topic}.md` 文件名
3. **`echo '["title1",...]' | ${SKILL_DIR:-$HOME/.claude/skills/interview}/scripts/interviewer dedup <dir>`** — 批量查重。`duplicate: true` → 换题；`suspicious: true` → LLM 判断是否调整。
4. `AskUserQuestion` 展示出题计划。

**Present plan via `AskUserQuestion`:**

```json
{
  "questions": [{
    "question": "本轮 10 道题：\n1. ⭐⭐⭐   Go — channel 底层实现\n2. ⭐⭐⭐⭐  Go — sync.Map 读写分离原理\n...\n确认开始？",
    "header": "出题计划",
    "options": [
      {"label": "开始", "description": "按计划出题"},
      {"label": "调整", "description": "我想换几道题"}
    ],
    "multiSelect": false
  }]
}
```

用户选"调整" → 对话修改后重跑 dedup，再展示。

## Phase 2: Interview (One at a Time)

**出题要求：** 问题要具体，指向明确的知识点，避免笼统的"核心原理是什么"。低难度问基础概念，高难度问实现细节和设计权衡。

**Direct text question** (not `AskUserQuestion`):

```
Q1/10 ⭐⭐⭐⭐
Go 的 channel 底层是怎么实现的？make(chan int) 和 make(chan int, 10) 在内存布局上有什么区别？

（回复"跳过"或"不知道"可跳过本题）
```

**Evaluate:**

```
✅ 正确 — 说到了 hchan 结构和环形队列，追问：晋升机制的触发条件？
⚠️ 部分正确 — 知道两个 map，但漏掉了 misses 计数和晋升时机
❌ 未答出 — 核心点是 xxx，关联到 yyy
```

**Follow-up:** ✅ → 追问一个更深的关联点（底层细节、边界条件、对比其他方案）。⚠️/❌ → 进入讲解模式。

**讲解模式（⚠️/❌ 触发）：**

先展示评估 + 标准答案要点（3-4 条），再开放提问。格式：

```
❌ 未答出 — 核心是 xxx

标准答案要点：
1. ...
2. ...
3. ...

有什么不清楚的？直接提问，理解后回复"下一题"继续。
```

讲解对话规则：

- 用户提问 → 深入解答（原理、代码示例、关联概念），可多轮追问不限次数
- 回复 **"下一题" / "懂了" / "继续"** → 结束讲解，进入下一题
- 回复 **"跳过"** → 放弃本题，跳过讲解
- 讲解内容写入 `topics/{topic}.md` 当前题目的「详细解析」部分
- 追问要点提炼后追加到 `guides/{topic}-guide.md`：

```markdown
---

## {题目标题}（{日期}）

### 讲解要点
- 要点 1

### 追问记录
**Q：**{用户追问}
**A：**{解答摘要}
```

- 文件不存在 → 新建 `# {Topic} 讲解笔记`；已存在 → 末尾追加；同轮多题同 topic → 合并

**After 10 questions:** 自动进入 Phase 3 commit，展示 Report（本轮结果 + 累计 stats）。等待用户说"继续"/"结束"/"复习"。

## Phase 3: Classify and Save

### 3.1 Commit via CLI

构造本轮结果 JSON，pipe 给 `${SKILL_DIR:-$HOME/.claude/skills/interview}/scripts/interviewer commit`：

```bash
echo '{"round":N,"questions":[...]}' | ${SKILL_DIR:-$HOME/.claude/skills/interview}/scripts/interviewer commit <dir>
```

新题：不传 `id`，CLI 自增分配。复习题：传已有 `id`，CLI 覆盖 result。

CLI 自动完成：tags 校验、bank.json + index.md 更新、correctRate/weakTopics 重算。输出：

```json
{"committed":10,"ids":[100,101,...],"newTotal":109,"correctRate":0.38,"weakTopics":["grpc","channel"]}
```

**`ids` 数组与 `questions` 数组按位置一一对应**（ids[0] 对应 questions[0]）。

**commit 失败 → 读 stderr，通常是 tags 不在 vocabulary 中，修正后重传。**

### 3.2 Write topic files

用 commit 返回的 `ids` 写入 `topics/{topic}.md`。文件不存在则创建，已存在则追加。

```markdown
## Q{id}. {题目标题}

### 问题

### 答案

#### 评估
✅/⚠️/❌ + 一句话

#### 详细解析
（标准答案）
```

### 3.3 Check weak topics → offer study guide

commit 输出的 `weakTopics` 已自动更新。检查本轮是否有 topic 全错或累计 rate ≤ 20%，如有则 `AskUserQuestion` 询问是否生成 guide：

```json
{
  "questions": [{
    "question": "你在 network 方向连续答错 3 题，需要生成一份技术解析文档帮你理解吗？",
    "header": "薄弱知识点",
    "options": [
      {"label": "生成", "description": "写一份 network-guide.md 到 guides/"},
      {"label": "不用", "description": "跳过，继续面试"}
    ],
    "multiSelect": false
  }]
}
```

用户确认 → generate `guides/{topic}-guide.md`。文件已存在则追加（`---` 分隔），不覆盖。

### 3.4 Report

展示 commit 输出 + topics/guides 写入情况。所有统计数据来自 commit 返回值，不手动计算。

## Phase 4: Continue

1. `AskUserQuestion` → 继续 / 复习错题 / 结束.
2. 继续 → Phase 1（plan 输出已自动反映最新覆盖率）→ Phase 2 → Phase 3 → loop.
3. 复习错题 → Phase 5.

## Phase 5: Review Mode（复习模式）

> 不出新题，从历史 ❌/⏭️ 的题目中随机抽取，巩固薄弱知识点。

### 5.1 读取错题池

`${SKILL_DIR:-$HOME/.claude/skills/interview}/scripts/interviewer review <dir>` → 从全量错题中随机取 5 道。返回：

```json
{
  "review": [
    {"id": 5, "title": "Pod 生命周期", "skill": "Kubernetes", "topic": "kubernetes"}
  ]
}
```

不足 5 道则全部返回。

读取对应的 `topics/{topic}.md` 获取原题内容和标准答案。

### 5.2 出题

`AskUserQuestion` 展示复习计划（题目列表 + 上次结果），三个选项：开始复习 / 换一批 / 返回。

### 5.3 答题

与 Phase 2 流程一致：逐题作答、评估、追问。

**关键区别：** 答完每题后，展示原始作答记录供对比：

```
你上次的回答：❌ 未答出
上次的解析：核心点是 xxx，关联到 yyy

这次你的回答是？
```

⚠️/❌ 同样触发讲解模式（同 Phase 2 规则），用户确认理解后再进入下一题。

答完所有复习题后，显示复习总结。

### 5.4 更新记录

构造复习结果 JSON，调用 `${SKILL_DIR:-$HOME/.claude/skills/interview}/scripts/interviewer commit`（同 Phase 3.1）。commit 自动更新 bank.json、index.md 的答对率和 weakTopics。

LLM 写入 `topics/{topic}.md`（追加复习记录）和 `guides/{topic}-guide.md`（如有讲解追问）。

### 5.5 循环

- 再复习一批 → 回到 5.1
- 出新题 → Phase 1
- 结束 → 退出

## Gotchas

**文件异常：**
| What happened | Rule |
|---------------|------|
| `bank.json` 存在但 `index.md` 缺失 | Ask to rebuild or start fresh |
| `topics/` / `guides/` 缺失 | `mkdir -p` 创建 |
| `resume.json` 缺失 | Phase 0 会要求生成 |

**出题边界：**
| What happened | Rule |
|---------------|------|
| plan 输出 tasks 总 count ≠ 10 | CLI 保证总和为 10，LLM 按 tasks 出题 |
| 简历信息不足（无年限/项目） | `totalYears=0`, `domain=null`, 全依赖 skills（w=1） |
| `skills` 与 `techStack` 同义词不同名 | LLM 在生成 resume.json 时合并（K8s→Kubernetes） |
| Topic file 标题重复 | 追加 suffix: `(2)` |

**用户行为：**
| What happened | Rule |
|---------------|------|
| 连续多题"不知道" | 降难度 3 题后恢复 |
| 修改 `resume.json` | 重算 weights，已出题目不回溯 |
| 复习模式说"复习"/"review" | 直接进 Phase 5 |

**复习/讲解：**
| What happened | Rule |
|---------------|------|
| 复习错题 < 5 道 | 全部纳入 |
| 同一题多次复习 | 追加记录，答对率取最新 |
| 讲解追问不限次数 | 直至用户说"下一题/懂了/继续" |
| CLI 命令失败（非零 exit code） | 读 stderr，修正输入后重试；`plan` 失败通常是 resume.json 格式问题 |
| `commit` 拒绝整批 | 检查 `tags` 是否全部 ⊆ vocabulary，逐条修正后重传 |
