# OpenClaw 适配说明

> 在 OpenClaw 中使用 MEM 论文工具包的完整指南

---

## 📥 安装

### 方式一：推荐（skill目录）

```bash
# 克隆到 skills 目录，OpenClaw 自动发现
cp -r mem-thesis-methodology ~/.openclaw/workspace/skills/
```

### 方式二：通过 Skill Workshop 加载

如果已通过 `skill_workshop apply` 安装了 `mem-thesis-methodology`，直接加载：

```
请在会话开始时说：加载 mem-thesis-methodology skill
或：帮我读一下 mem-thesis-methodology 的方法论
```

---

## 🖥️ 调用方式

在 OpenClaw 中有三种调用方式：

### 方式一：对话加载（最简单）

```
帮我看一下 mem-thesis-methodology 的流程，我开始写论文
```

### 方式二：加载具体阶段卡片

```
我要写文献综述了，帮我读 stages/02-文献调研.md
```

### 方式三：自动编排（高级）

```bash
# 用 cron 设置文献自动追踪（需先配置关键词）
# 参考 ADVANCED.md → 进阶二
```

---

## 🛠️ 脚本使用

```bash
# 1. 检测学术技能安装情况
python {this_skill}/scripts/check_skills.py

# 2. 安装 Python 依赖
python {this_skill}/scripts/install_deps.py --install

# 3. 初始化论文工作区
python {this_skill}/scripts/setup_workspace.py /path/to/thesis

# 4. 文献检索（需要 literature-review skill）
python {this_skill}/scripts/vendor/lit_search.py search "关键词" --limit 30 --source all

# 5. 引文格式化
python {this_skill}/scripts/vendor/format_cite.py "论文标题" --format gb7714
```

---

## 🔗 Skill 映射表

| 功能 | OpenClaw Skill | 对应脚本 |
|------|---------------|---------|
| 文献检索 | `literature-review` | `vendor/lit_search.py` |
| 引文格式化 | `citation-verifier` | `vendor/format_cite.py` |
| PDF解析 | `pdf-parser-mineru` | `vendor/pdf_parser.py` |
| 模拟人工语言润色 | `humanizer-academic-zh` | —（知识性skill） |
| 数据清洗 | `data-cleaner` | — |
| 排版 | `paper-formatting` | — |
| 深度调研 | `deep-research-pro` | — |
| 图表生成 | `chart-image` | — |
| 统计分析 | — | `fallback/` 内有 Python 脚本 |

---

## ⏰ 自动追踪（cron 配置）

```bash
# 每周一上午9点自动跑文献追踪
# 用 openclaw cron 添加任务

schedule:
  kind: cron
  expr: "0 9 * * 1"
  tz: "Asia/Shanghai"
payload:
  kind: agentTurn
  message: >
    请运行文献追踪任务：
    用 literature-review 搜索关键词：{你的关键词}
    过去一周的新文献，去重后选出3-5篇最相关的
    生成周报存到 {base_dir}/outputs/literature_review/weekly/
```

---

## ⚠️ 注意事项

- `delivery.mode` 在 isolated cron 中应设为 `none`，用内部 message 推送结果
- 模型选择：写作用 deepseek-v4-flash（足够），精修用更强模型
