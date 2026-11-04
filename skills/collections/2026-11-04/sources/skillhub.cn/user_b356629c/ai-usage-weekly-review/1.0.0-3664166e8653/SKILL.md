---
name: ai-weekly-review
version: 1.0.0
display_name: AI 使用周报
display_name_en: AI Weekly Review
description: "扫描上一周 AI 工具的实际使用情况，产出一份 11 页 PPT 周报。数据源两端：本地 Agent（会话数、提问轮次、工具调用、Token、自动化运行状态）与飞书（妙搭应用更新、应用 ERROR 日志、妙记、云文档）。固定分析口径：救火占比 =（排障类+分析类调用）÷ 总调用；L1–L5 成熟度必须分「个人能力级 / 组织落地级」双主体定位；五维能力（场景覆盖·使用深度·自建能力·自动化运行·组织复制）0–100 自评。11 页结构：封面/核心结论/用量总览/会话明细/场景分布/飞书侧/成熟度定位/五维能力/学习方向/拓展方向/30-60-90 行动路线。内置 5 个已验证脚本（init_report.sh / collect_wb.py / collect_lark.sh / parse_lark.py / analyze.py）与一页纸 SOP.md。触发：每周一定时自动化；用户说「AI 使用周报」「上周 AI 总结」「扫描 AI 使用情况」「AI 应用水平评估」「我这 AI 水平什么 level」。不触发：单次要某个数据点的临时查询；与 AI 使用统计无关的任务。"
description_en: "Scan last week's real AI tool usage and produce an 11-page PPT weekly review. Two data sources: the local agent (sessions, turns, tool calls, tokens, automation run status) and Feishu/Lark (app updates, app ERROR logs, meeting notes, cloud docs). Fixed analytics: firefighting ratio = (troubleshooting + analysis calls) / total calls; L1-L5 maturity must be scored for two subjects separately - individual capability vs organizational adoption; five-dimension self-assessment (coverage, depth, self-built, automation, replication) on 0-100. 11-page structure: cover / key findings / usage overview / session detail / scenario mix / Feishu / maturity / five-dimension / learning paths / expansion paths / 30-60-90 roadmap. Ships 5 verified scripts and a one-page SOP.md. TRIGGER: a Monday recurring automation; user asks for AI weekly review, last week's AI summary, AI usage scan, or an AI maturity assessment. DO-NOT-TRIGGER: one-off lookups of a single metric; tasks unrelated to AI usage analytics."
license: MIT
compatibility: "WorkBuddy（安装到 ~/.workbuddy/skills/）；Python 3.13（仅用标准库，无需 pip）；lark-cli v1.0.95（飞书侧，可选，未授权时该端数据缺失并在报告内注明）；slidep 6.4.1（出 PPT）；Windows + git bash（脚本按该环境编写，命令内含 PATH 修复）。macOS/Linux 需调整脚本内的绝对路径与 Bash 前缀。"
metadata:
  author: 使用者
  category: 办公效率
  output_format: pptx
  pages: 11
  prerequisites: "飞书侧需 lark-cli 且 user token 有效；出 PPT 需 slidep"
agent_created: true
---

# AI 使用周报（Weekly AI Review）

为 使用者（<公司名> · 制造部负责人）生成每周 AI 应用复盘报告。
固定 11 页 PPT，固定分析路径，固定输出规范。

## 何时使用
- 每周一自动化触发（automation id `ab8497d1-2acc-4137-8b67-35ad249d45d3`，每周一 09:00）
- 用户主动要求扫描 AI 使用情况、评估 AI 应用水平、出周报

## 执行流程（五步，不可跳步）

### 第 0 步：一键初始化（推荐）
```bash
export PATH="/usr/bin:/bin:$PATH"
bash $SKILL_DIR/scripts/init_report.sh [出报日期]
# 输出 START / END / WEEK / DIR / PPTX，后续步骤直接用这些变量
```
已存在同名 pptx 时会**跳过创建**（保护用户可能正在预览的文件）。

### 第 1 步：确定统计区间
用 shell 取当前时间，**禁止自己推算 Unix 时间戳**。区间 = 上周一 00:00 至本周一 00:00（Asia/Shanghai）。
同时算出 ISO 周数与出报日期，用于命名：`$OUTPUT_BASE/AI使用周报_第XX周_MMDD/`。

### 第 2 步：扫 WorkBuddy 侧（脚本已固化，直接跑）
```bash
export PATH="/usr/bin:/bin:$PATH"
cd <工作目录>
"$PY" \
  $SKILL_DIR/scripts/collect_wb.py \
  --start <START> --end <END> --out facts_workbuddy.json
```
脚本已处理：只读开库、按**内容时间戳**逐行过滤、跨周长命会话补齐、token 取 `used`、工具分布、自动化状态。
输出含 `sessions[]`（含 questions/highlights 供归纳"干了什么"）与 `automations[]`。
脚本内已固化的三个坑见 `references/data-sources.md`，**不要退回到手写 SQL + mtime 过滤**。

### 第 3 步：扫飞书侧（脚本已固化，直接跑）
```bash
export PATH="/usr/bin:/bin:$PATH"
cd <工作目录>
bash $SKILL_DIR/scripts/collect_lark.sh \
  <START> <END> . "app_id1,app_id2,app_id3"
# 退出码 2 = 授权过期
```
常用看板 app_id（丰田381D `<看板A_app_id>`、焊装物料拉动 `<看板B_app_id>`、冲压仪表盘 `<看板C_app_id>`）。
若退出码为 2，按 `references/data-sources.md` 第 5 节生成二维码 → present_files → 等用户确认 → 完成登录 → 重跑本脚本。

### 第 4 步：按固定口径分析
```bash
"$PY" \
  $SKILL_DIR/scripts/analyze.py \
  --wb facts_workbuddy.json --lark facts_lark.json
```
自动算：会话数 / 调用数 / 深度（调用÷会话）/ Token / 自动化停摆数 / 看板 ERROR 区间内外分布，
并追加到 `$OUTPUT_BASE/AI使用周报/history.jsonl`（append-only，跑满 4 周可出趋势）。

脚本算完后，**AI 仍需人工判断**的三项（见 `references/analysis-playbook.md`）：
1. **救火占比** = (排障类 + 分析类调用) ÷ 总调用 —— 需先给会话分类
2. **L1–L5 坐标**：个人能力级 + 组织落地级，分别定位
3. **五维打分**：场景覆盖 / 使用深度 / 自建能力 / 自动化运行 / 组织复制（0–100）

### 第 5 步：出 11 页 PPT
1. 复制 `templates/DESIGN.md`、`templates/STORY.md`、`templates/slides/*.slide.md` 到工作目录（init_report.sh 已做）
2. `slidep create "<名>.pptx"`（init_report.sh 已做）
3. 逐页：`slidep lint <pptx> --dsl-file slides/NN.slide.md` 通过后再 `slidep upsert-dsl`
   - lint 输出被字体警告刷屏，必须用 `2>/dev/null | grep -a -o '{"ok".*'` 才能看到 JSON
   - **替换已有页必须带 `--page-index`（0 起）**，否则会追加成新页
4. 每页必须零 diagnostic
5. 交付前用 zipfile 数 `ppt/slides/slideN.xml` 确认是 11 页
6. `present_files` 打开，回复给三条核心判断 + 一句话结论

## 固定 11 页结构

| 页 | 内容 | 备注 |
|:--|:--|:--|
| 01 | 封面 | 三词结论 + 一句话 |
| 02 | 核心结论 | 用得深 / 铺得窄 / 没闭环 三卡 + 坐标判断 |
| 03 | 用量总览 | 会话数、调用数、token、自动运行次数；工具分布条 |
| 04 | 会话明细 | 日期·场景·专家·提问调用·产出 |
| 05 | 场景分布 | Top4 场景按调用量 + 救火占比结论 |
| 06 | 飞书侧 | 应用数、妙记数、落地状态、ERROR 日志表 |
| 07 | 成熟度定位 | L1–L5 阶梯 + 个人/组织双列落点 |
| 08 | 五维能力 | 五条横向评分条 + 长短板差距结论 |
| 09 | 学习方向 | 4 条，每条含为什么 + 具体动作 |
| 10 | 拓展方向 | 4 条，每条含为什么 + 具体动作 |
| 11 | 行动路线 | 30/60/90 天，含负责人与节点 + 验收标准 |

## 设计规范（勿改）
- 画布 1280×720，padding `20px 70px`
- 微软雅黑；主色 `#0F172A`，辅色 `#3B82F6`，告警红 `#C8102E`，黄 `#F59E0B`，灰 `#94A3B8`/`#F1F5F9`/`#E2E8F0`
- 标题区 90px（含 4px×28px 蓝色竖条），页脚 50px 标「AI 使用周报 · 第XX周 · 日期区间」+「NN / 11」
- 一页一结论，结论条放在页底

## 业务事实（重要，勿写错）
- **冲压半成品库存看板、焊装车间物料拉动看板已以电子播放形式在现场落地**（电子播放形式），属实质运行中的看板，不是"未上线"
- 三看板（丰田381D / 焊装物料拉动 / 冲压仪表盘）的 ERROR 日志同源：妙搭多维表格能力调用不通。该问题 09-08 已提出，**跟踪观察一周（9-14~9-21）后统一修改**，不得写成"至今未修复"或"大屏显示旧数据"
- **报错必须区分「区间内」与「截至今天」**：第 37 周实测——上周区间内仅冲压仪表盘 18 条（09-12:11、09-13:7），丰田381D、焊装物料拉动上周均为 0；三者的报错集中在 09-14（今天）各约 50 条。写成"上周三看板持续报错"是错的
- `log-list` 只返回最近 50 条，上周完整分布不可回溯 —— 报告须注明此数据缺口
- 停机标准恒为 5%；OCR 设备代码需按字典校正（S↔5、6↔7 易错）
- **三条自动化长期 PAUSED**（不是两条）：每日汇总表备份、每日简历筛选推荐-<公司名>汽车、制造部每日出勤异常推送（8:45）。每次周报必须逐条列出并告警
- 第 37 周已发报告用的是**旧口径**（mtime 过滤：9 会话 / 1476 调用 / 114 万 token）。新脚本口径更准（12 会话 / 1249 调用 / 121.6 万 token），差异原因见 data-sources.md 第 0 节。**从第 38 周起统一用新口径**，历史周不做追溯修改，但趋势对比时需注明口径变更

## 纪律
- 数据缺口在对应页内注明，**禁止编造数字**
- 百分比必须能从调用量推导，不确定口径就只报绝对数
- Bash 工具 PATH 缺 coreutils：每条命令前 `export PATH="/usr/bin:/bin:$PATH"`，用 `/usr/bin/head|ls|grep|tail|mkdir` 绝对路径
- 不得强制关闭用户正在预览的文件
- 交付前把结论追加写入工作空间 `.workbuddy/memory/YYYY-MM-DD.md`
