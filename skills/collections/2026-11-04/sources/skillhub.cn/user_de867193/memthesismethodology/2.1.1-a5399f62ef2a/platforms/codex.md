# Codex 适配说明

> 在 Codex（OpenAI Codex CLI / Codex App）中使用 MEM 论文工具包的完整指南

---

## 📥 安装

Codex 没有"skill 系统"，使用方式是将内核文件注入对话：

### 方式一：一次性加载（推荐）

把整个工具包放到 Codex 的工作目录中，然后：

```
请读取 mem-thesis-methodology/README.md，我需要写MEM论文
```

Codex 会读取 README 并了解完整框架。需要特定阶段时再读对应卡片。

### 方式二：按需加载（阶段性）

```
请读取 mem-thesis-methodology/stages/02-文献调研.md
我现在在文献调研阶段，按卡片指引帮我推进。
```

---

## 🖥️ 调用方式

Codex 的核心能力是**代码执行 + 文件操作**，所以调用策略是：

### 写作阶段

```
你现在是我的MEM论文写手。
请阅读 stages/07-正文章节辅导.md 的提示词模板，按那个方式来。
当前任务：写C3问题诊断章节。
```

### 数据分析阶段

```
你现在是数据分析师。
请阅读 stages/05-数据计算.md，我的数据在 {path}/00_原始资料库/ 下。
先运行描述统计，然后做信效度检验。
```

### 评审阶段

```
你现在是严厉的审稿人。
请阅读 stages/08-模拟人工语言润色.md 中的三轮评审策略。
开始第1轮自审。
```

---

## 🛠️ 脚本使用

Codex 可以**直接在终端中运行** Python 脚本：

```bash
# 安装依赖
python mem-thesis-methodology/scripts/install_deps.py --install

# 初始化工作区
python mem-thesis-methodology/scripts/setup_workspace.py /path/to/thesis

# 运行分析脚本
python mem-thesis-methodology/scripts/fallback/literature_search.py --query "FAHP 项目管理" --limit 10
```

---

## 🔗 Skill 映射

Codex 没有内置的"skill"概念，但可以这样映射：

| 功能 | Codex 实现方式 | 对应工具包资源 |
|------|---------------|-------------|
| 文献检索 | 用 web_fetch 爬 Bing/百度学术 + Python 解析 | `stages/02-文献调研.md` |
| 引文格式化 | 手动给出 GB/T 7714 格式 + 验证 | `stages/02-文献调研.md` |
| PDF解析 | Codex 内置文件读取 + Python 解析 | `scripts/vendor/pdf_parser.py` |
| 模拟人工语言润色 | 应用 stages/08 的9条规则 | `stages/08-模拟人工语言润色.md` |
| 数据清洗 | pandas 直接处理 | `stages/05-数据计算.md` |
| 排版 | python-docx 直接生成 | `stages/09-格式审查.md` |
| 图表 | matplotlib + Vega-Lite | `stages/06-数据计算与绘图.md` |
| 统计分析 | scipy/numpy/statsmodels | `stages/05-数据计算.md` |

---

## ⚠️ 注意事项

- Codex 的 web_fetch 权限：需要确保网络访问不受限
- 文件路径：Codex 中的路径是工作目录相对路径
- 模型选择：写作用默认模型，评审时建议切换模型（如有条件）
- 没有 cron 功能：如需自动追踪，使用系统的 cron 或 macOS 的 launchd
