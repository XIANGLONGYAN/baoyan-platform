# AnyPlatform 通用平台适配（自包含 · 跨平台）

> ⚠️ **本文件是本工具包用于任意平台（Codex / WorkBuddy / Claude / 其他 AI）的通用适配层**。
> 它让工具包做到"**解压即用、不依赖任何平台的 skill 注册表**"。

---

## 一、为什么需要本文件

不同平台的 AI（Codex、WorkBuddy、OpenClaw 等）默认装的 skill 集不一样。Codex 不知道 skillhub 是什么，但它能"读了文档就按文档干"。所以：

**核心原则：让工具包自包含——能打包的内容都打在 bundled/ 里，需要的运行环境给通用替代。**

---

## 二、工具包自包含清单

| 能力 | 自包含载体 | 是否需外部 |
|------|-----------|-----------|
| 论文全流程方法论 | `stages/` 19 张卡 | ❌ 无需，纯文档 |
| 降重方法论 | `bundled/降重/`（三模块，来自 paper-deweight-fd）| ❌ 已自包含 |
| Word 生成规范 | `bundled/Word生成规范.md` + `scripts/fallback/format_paper.py` | ⚠️ 需 python-docx |
| 数据清洗 | `scripts/clean.py` | ⚠️ 需 pandas |
| 绘图 | `scripts/fallback/plot_templates.py` | ⚠️ 需 matplotlib |
| Markdown→docx | `scripts/fallback/format_paper.py` | ⚠️ 需 python-docx |
| 外部评审框架 | 见 DEPENDENCIES.md（skillhub 引导）| ⭕ 引导下载 |
| 精美 PPT 模板 | 见 DEPENDENCIES.md（skillhub 引导）| ⭕ 引导下载 |

> ⚠️ 标记的"需 python-docx / pandas / matplotlib"是**通用 Python 库**，任何能跑 Python 的环境
> 都能 `pip install`，不依赖平台特定 skill。

---

## 三、在任意平台启用的标准话术

把 zip 解压后，对任何平台的 AI 说：

```
你是一个 MEM 论文写作助手。请先完整读取并理解我提供的《mem-thesis-methodology》
工具包目录。它包含：
- stages/（19 张阶段卡，论文全流程方法论）
- bundled/（自包含参考：降重方法论、Word 生成规范）
- scripts/（Python 脚本：数据清洗、绘图、Markdown转Word）

请先读 stages/16-全流程导航.md 了解整体流程。
然后告诉我：我现在在{选题/开题/写正文/分析数据/改论文}阶段，应该读哪张卡、下一步做什么。
当我说"开始{某环节}"，按对应阶段卡执行；需要跑代码时用你的 Python 环境，
缺库就先 pip install。
```

---

## 四、跨平台差异处理

| 平台 | 说明 |
|------|------|
| **OpenClaw** | 有完整 skill 生态，可按 `platforms/openclaw.md` 深度集成（cron 自动追踪等）|
| **Codex** | 无 skillhub 概念，但能跑 Python。用本文件的话术启用，缺的库先 pip |
| **WorkBuddy** | 按 `platforms/workbuddy.md` 适配；同时可用本文件话术备用方案 |
| **Hermes** | 按 `platforms/hermes.md`；可用本文件话术 |

---

## 五、运行时依赖检查（任何平台）

首次使用时，让 AI 检查并安装 Python 依赖：

```bash
python -c "import docx, pandas, matplotlib" 2>/dev/null \
  && echo "依赖齐全" \
  || pip install python-docx pandas matplotlib
```

> 这是通用依赖（pip 生态），与平台无关。

---

## 六、无法自包含时的三条路（按优先级）

当某个能力无法自包含（如 47 套 PPT 模板、外部评审框架）：

1. **bundled/ 自包含**（已做）：降重、Word 规范
2. **skillhub 引导下载**：在 DEPENDENCIES.md 给出一键安装命令
3. **AI 自主搜索备用方案**：让 AI 主动去 skillhub/clawhub 搜关键词装相似 skill（见 DEPENDENCIES.md）
