---
name: agent-memory-master
slug: agent-memory-master
displayName: Agent记忆管理大师
displayNameEn: Agent Memory Master
display_name: Agent记忆管理大师
display_name_en: Agent Memory Master
version: 1.1.0
summary: 智能体分层记忆全生命周期管理——四层架构、冲突不静默覆盖、敏感信息过滤、Token 预算控制与任务后自我反思，让智能体跨会话不忘、不乱、不膨胀。
license: MIT
category: 系统工具
platforms: [WorkBuddy, Claude Code, Codex]
tags:
  - 记忆管理
  - 智能体
  - 上下文管理
  - 知识库
  - 去重合并
  - 冲突检测
  - 隐私过滤
description: Agent记忆管理大师——智能体分层记忆全生命周期管理。四层架构（工作/情景/语义/程序记忆）加归档层，配套 25 条命令的纯标准库 CLI，离线可用。当需要写入或检索智能体记忆、初始化记忆目录、防止跨会话遗忘与记忆错乱、治理记忆冗余与冲突、做记忆体检与 Token 预算控制时使用。内置敏感信息过滤（API 密钥/令牌/手机号/身份证号/银行卡号/邮箱等命中即脱敏拦截）、冲突双版本保留不静默覆盖、as-of 时间点回溯、快照回滚与只归档不删除红线。任务后自动反思，同一模式累计满三次晋升为规则。触发词：记一下、记住了吗、之前说过、帮我找找记忆、初始化记忆、记忆管家、整理记忆、记忆体检、快照、回滚记忆、导出记忆。
description_zh: Agent记忆管理大师——智能体分层记忆全生命周期管理。四层架构（工作/情景/语义/程序记忆）加归档层，配套 25 条命令的纯标准库 CLI，离线可用。当需要写入或检索智能体记忆、初始化记忆目录、防止跨会话遗忘与记忆错乱、治理记忆冗余与冲突、做记忆体检与 Token 预算控制时使用。内置敏感信息过滤（API 密钥/令牌/手机号/身份证号/银行卡号/邮箱等命中即脱敏拦截）、冲突双版本保留不静默覆盖、as-of 时间点回溯、快照回滚与只归档不删除红线。任务后自动反思，同一模式累计满三次晋升为规则。触发词：记一下、记住了吗、之前说过、帮我找找记忆、初始化记忆、记忆管家、整理记忆、记忆体检、快照、回滚记忆、导出记忆。
description_en: Agent Memory Master is a full lifecycle memory manager for agents. Four layers of working, episodic, semantic and procedural memory plus an archive layer, driven by a pure standard library CLI with 25 commands, fully offline. Use it to write or retrieve agent memory, initialize a memory directory, prevent cross session forgetting and mix-ups, govern redundancy and conflicts, run health checks, control token budgets. Built in protections mask sensitive data such as API keys, tokens, phone numbers, ID and bank card numbers and emails before storage, plus dual version conflict handling that never silently overwrites, as-of point in time lookup, snapshot rollback and an archive only red line where nothing is deleted. It reflects after each task and promotes recurring patterns into rules after three occurrences. Trigger phrases include remember this, did I mention, find my memory, initialize memory, memory housekeeper, tidy memory, memory checkup, snapshot, rollback and export memory.
metadata:
  author: zhuangzhu
  version: "1.1.0"
  display_name: Agent记忆管理大师
  display_name_en: Agent Memory Master
  category: 系统工具
  platform: Cross-platform
  runtime: Python 3.10+
---

# Agent记忆管理大师

分层记忆 + 智能调度 + 优先级主线的全生命周期记忆管理。解决智能体长会话、跨会话使用后的三类痛点：**记忆错乱**（新旧混杂、错误覆盖）、**效率低下**（无关历史涌入上下文）、**主次不分**（临时细节抢占主线）。

## 一、记忆架构（四层 + 归档状态）

| 层 | 目录 | 存什么 | 生命周期 |
|----|------|--------|----------|
| 工作记忆 | `memory/working/HOT_MEMORY.md` | 当前会话焦点、主线任务、临时待办 | 随会话动态更新，会话结束提炼下沉 |
| 情景记忆 | `memory/episodic/YYYY-MM-DD.md` | 每日发生了什么（流水账） | 只追加不修改，超过保留期降权 |
| 语义记忆 | `memory/semantic/topics/*.md` + `entities.jsonl` | 去重合并后的知识、事实、用户偏好；实体—关系—属性图 | 长期保留，持续合并去重 |
| 程序记忆 | `memory/procedural/*.md` | 可复用流程、操作步骤、坑清单 | 长期保留，随实践迭代 |
| 归档状态 | `memory/archive/` | 任何层降级来的低频历史 | 默认不参与推理，按需检索，**永不删除** |

长期记忆按「实体—关系—属性」组织（本体图），保证跨会话一致性与检索消歧；同名实体通过类型 + 属性 + 关系区分，不靠文件名猜。

架构细节、目录初始化与旧结构迁移见 `references/01-架构与分层.md`、`references/06-迁移指南.md`。

## 二、触发与不触发

**触发**（命中任一即加载本技能）：
- 用户说「记一下 / 记住了吗 / 之前说过 / 上次那个」——记忆写入或召回
- 用户说「初始化记忆 / 搭建记忆系统 / 记忆搬家」——开箱初始化或迁移
- 用户说「整理记忆 / 记忆太乱 / 去重 / 体检 / 快照 / 回滚 / 导出」——记忆治理
- 会话变长、跨天续作、切换项目——主动维护触发（无需用户开口，见第三节）

**不触发**：
- 纯一次性问答、无需跨会话保留的信息（如「今天天气怎么样」）
- 用户明确要求「这次不用记」——当次不写，不反驳
- 与记忆无关的文件读写/代码任务（除非用户同时提到记忆）

## 三、标准工作流

### 3.1 响应前：主动检索与命中判断（无需显式指令）

每次响应前，按顺序判断是否需要检索记忆：

1. **问历史**：用户问「之前 / 上次 / 还记得 / 为什么当初」→ 必须检索，拿不到就说查过没有，禁止编造。
2. **熟域开工**：任务落在已有记忆覆盖的领域（项目、工具、坑）→ 先检索相关主题与程序记忆再动手。
3. **红线相关**：任务涉及用户设过的红线/偏好/硬规矩 → 先读语义记忆中对应条目。
4. 其余情况不检索，避免无关历史涌入上下文。

检索用三路召回：**别名强匹配**（人工声明的同义表述，权重最高）→ 词法命中（标题/正文/标签）→ 轻量语义近似（字符二元组，离线）。后端不可用时自动降级为词法匹配并提示，不静默失败；对召回结果做相关性打分，只放 Top-K（默认 5，上限 20）进上下文。

用 `search --explain` 可逐条看到「为什么这条被召回」——命中了别名、标题、正文、标签还是字面近似，以及本体图实体是否直接匹配。被问「为什么这条被召回」时据实回答，不含糊。

**同义表述召不回时，写入时就补别名**：`record --alias "送桩,桩送桩,送桩深度"`。别名是人工可信的强信号，比向量检索更可控，尤其在行话化领域。

### 3.2 上下文装配（开工前的默认动作）

任务落在熟域时，先跑 `context-pack` 取最小充分上下文包，而不是手工挑文件：

```
python scripts/memory_cli.py context-pack --task default --query "关键词" --region 深圳 --budget 2000
```

产出四段：**① 硬约束（红线/偏好，必须先看）② 主线与未完成任务 ③ 相关操作流程 ④ 本体图实体**。受 `--budget` 硬约束，超预算时按优先级裁剪并**逐条明示丢了什么**，绝不静默截断。

### 3.3 记忆写入（record）

- **增量写入**：信息确实新增或变更才写；重复内容不重复记录。
- **分层落盘**：流水进 episodic；提炼后的事实/偏好进 semantic；可复用流程进 procedural；当前焦点进 working。
- **带时间戳与来源**：每条记录含 `logged`（ISO-8601）、`source`（对话/工具/用户反馈）、`priority`、`tags`。
- **冲突检测**：与既有记忆矛盾时，**不静默覆盖**——登记到 `memory/conflicts/CONFLICTS.md`，按第四节规则取舍。
- **敏感信息过滤**：写入前自动扫描，命中即拦截脱敏（见第四节）。

### 3.4 记忆整理（定期 / 用户要求）

- **合并去重**：相似条目给出候选组，逐组确认后合并；**只标记、不删除**。
- **过时处理**：被新结论取代的旧条目标记「已取代（superseded）」，保留原文可回溯「当时为真」；不删除。
- **衰减归档**：低频、超期、已被替代的条目降权或转入 `archive/`；归档可恢复，删除才不可逆。
- **治理**：折叠冗余、补缺失描述、压缩超长文件（先 dry-run 预览再执行）。

### 3.5 任务后：自我反思与规则迭代（reflect）

任务完成、出错、被用户纠正后，无需指令即执行：

1. 记一条反思（`reflect`）：类别 = correction / insight / knowledge_gap / best_practice / error。
2. 带稳定 `Pattern-Key`；重复出现的模式累计 `Recurrence-Count`。
3. **晋升规则**：同一 Pattern-Key 出现 ≥3 次、跨 ≥2 个任务、30 天窗口内 → 提炼成一条短规则，晋升到语义记忆或用户级规范文件（AGENTS.md / MEMORY.md 等），原条目状态改 `promoted`。
4. 用户纠正过的口径一律入库，下个项目开工先检索。

### 3.6 主线管理

- 维护主索引 `memory/index.json`：当前唯一主线 + P0/P1/P2 任务 + 状态（进行中/阻塞/已完成）。
- 分支任务标注为子任务，不抢占主线资源；主线被阻塞时主动提示，不盲目绕行。
- 用户随时可问「当前主线是什么 / 你记得什么」——直接读索引与记忆快照回答，不许含糊。

## 四、安全边界（红线，不可绕过）

### 4.1 隐私与敏感信息过滤

- **默认拦截**：API Key、Token、密码、手机号、身份证号、银行卡号、邮箱、住址、报价/合同/结算额、客户名单等，命中正则即拦截，脱敏为占位符（如 `[已拦截-疑似密钥]`）后再入库；绝不明文写入。
- **例外**：用户显式说明「这条必须原样记」才可写入原文，且只能留在本地文件，禁止外传。
- **禁止外传**：记忆库内容不得上传、发送、共享给任何外部服务；联网检索只发提问、不发记忆内容。

### 4.2 体积与条数上限（超限即报警并引导 compact/archive，不静默膨胀）

| 项 | 默认上限 | 超限动作 |
|----|----------|----------|
| 单文件体积 | 200 KB | 提示 compact |
| 单条记忆 | 2000 字 | 拒绝写入，要求拆分 |
| 每日日志 | 100 KB/天 | 提示下沉提炼 |
| 记忆库总量 | 50 MB 或 5000 条 | 提示 archive/dedup |
| 检索召回 Top-K | 默认 5，最大 20 | 超出截断并说明 |
| 快照保留 | 最近 10 份 | 超出淘汰最旧 |

上限可在 `memory/config.json` 调整，调整本身记入治理日志。

### 4.3 记忆冲突取舍规则

按优先级裁决，**任何冲突都必须登记，禁止静默取一个值**：

1. **用户显式确认优先**——用户明说的最新口径直接生效，旧值标记 superseded 留痕。
2. **时间就近其次**——无用户确认时，新信息默认优先，但旧值不删、可回溯。
3. **红线类不自动取舍**——涉及安全、隐私、合规、金额承诺的冲突，一律摆出双方内容请用户拍板。
4. 冲突条目带「冲突点 + 各方说法 + 采用值 + 待确认项」，解决后闭环。
5. **闭环必须给理由**：`resolve <ID> --keep old|new --reason "..."`。理由会写进 CONFLICTS.md，否则同一个冲突过几个月会重新浮出、且无人能解释当初为何这样选。未给 `--reason` 会明确提示理由缺失。
6. 地区类实体（`QuotaItem`/`Measurement`/`CaseRef` 等）**入库前必须显式声明 `region`**，缺失或填「待定」一律拦截——地区不明是跨地区口径混用最主要的入口。

### 4.4 删除红线

整理动作**只归档、不删除**。确需删除记忆文件时：先列影响面清单（路径、大小、被哪些条目引用），经用户明确同意后才可执行，且优先移入回收式归档而非物理删除。

## 五、命令速查

统一入口：`python scripts/memory_cli.py <命令> [参数]`（默认根目录 `./memory`，可用 `--root` 覆盖）。

| 命令 | 用途 |
|------|------|
| `init [--root DIR]` | 开箱初始化目录、模板、配置 |
| `record --layer L --content "..." [--alias a,b] [--tags t1,t2] [--priority P0\|P1\|P2]` | 写入一层记忆（自动过滤敏感信息、冲突检测）；`--alias` 声明同义表述 |
| `search "关键词" [--layer L] [--tag T] [--top-k N] [--as-of 日期] [--explain] [--region 地区] [--entity-type 类型]` | 三路检索（别名强匹配 + 词法 + 轻量语义），支持时间点回溯与本体图过滤 |
| `context-pack --task 类型 [--query Q] [--region 地区] [--budget N] [--out 路径]` | 装配最小充分上下文包：硬约束 + 主线 + 相关流程 + 相关实体，受 Token 预算硬约束 |
| `load [--task 类型] [--days N] [--top-k N]` | 按任务类型粗筛加载（跨会话恢复场景） |
| `report` | 记忆清单/统计报告 |
| `health` | 体检打分（陈旧/孤儿/冲突/近似重复/体积） |
| `dedup [--apply]` | 近似重复候选组（默认只预览） |
| `govern` | 写入治理：折叠冗余、补描述 |
| `snapshot --label 说明` / `snapshot --list` / `snapshot --restore ID --execute` / `snapshot --verify` | 快照、回滚、完整性校验 |
| `compact --budget N [--apply]` | 压实到 Token 预算内（默认 dry-run 并列出逐条变更明细） |
| `stale --days N` | 陈旧记忆审计 |
| `archive ID` / `restore ID` | 归档 / 恢复（永不删除） |
| `export [--out 路径]` / `import 备份包` | 备份 / 恢复 |
| `reflect --category C --content "..."` | 任务后反思入库 |
| `promote` | 按晋升规则提炼递归模式 |
| `stats` / `doctor` | 用量统计 / 系统诊断 |
| `entity create\|relate\|query\|validate` | 本体图实体—关系操作与约束校验（含地区必填） |
| `thread show\|set` / `task add\|list\|done\|block` | 主线与任务（P0/P1/P2）管理 |
| `resolve CONF-ID --keep old\|new [--reason "..."]` | 冲突闭环（`--reason` 写入裁决留痕） |
| `verify` / `selftest` | 五场景验收自检 / 七项内部自测（敏感过滤、阈值、解析回环、本体图校验、别名回环、地区约束、上下文装配） |

完整参数、输出格式与示例见 `references/03-命令手册.md`。

## 六、交互规范

- **静默运行**：日常读写调度对用户透明，不逐条汇报。
- **必要时提示**：仅记忆冲突、主线阻塞、关键信息缺失、超限报警时主动询问。
- **可解释**：用户问「你记得什么 / 当前主线 / 为什么这条被召回」时，能列出记忆快照、索引状态、召回评分与来源。
- **说人话**：所有交互用自然语言完成，不让用户记命令。

## 七、参考文件索引

| 文件 | 内容 |
|------|------|
| `references/01-架构与分层.md` | 四层模型、本体图、目录结构、主索引 |
| `references/02-工作流详解.md` | 检索调度、写入、整理、反思、主线全流程 |
| `references/03-命令手册.md` | 全部命令的参数、输出与示例 |
| `references/04-安全与隐私.md` | 敏感信息规则、上限、冲突取舍、删除红线 |
| `references/05-验收与验证.md` | 五场景验收标准与验证清单 |
| `references/06-迁移指南.md` | 从旧平铺结构迁移到四层结构 |
| `templates/` | MEMORY.md、HOT_MEMORY.md、日志、主题、流程、schema.json、CONFLICTS 等模板 |

## 八、安装与验证

**安装**（二选一）：

1. 目录安装：将整个 `agent-memory-master/` 文件夹复制到技能目录（用户级 `~/.workbuddy/skills/`，或项目级 `<工作区>/.workbuddy/skills/`），重启会话生效。
2. 压缩包安装：解压发布 zip 后按上述路径放置。

**首次使用**：对智能体说「初始化记忆」→ 自动创建 `memory/` 全套目录与模板（幂等，不覆盖已有文件）。

**验证**（约 2 分钟）：

```bash
# 1. 初始化（在任意工作目录执行，生成 ./memory）
python scripts/memory_cli.py init

# 2. 写入一条（带别名）+ 用同义表述检索命中
python scripts/memory_cli.py record --layer semantic --content "钢筋算量默认走广联达GTJ规则" \
  --alias "钢筋口径,GTJ规则" --tags 造价,钢筋 --priority P0
python scripts/memory_cli.py search "GTJ规则" --explain

# 3. 装配上下文包（受 Token 预算硬约束）
python scripts/memory_cli.py context-pack --query "钢筋" --budget 2000

# 4. 体检 + 快照 + 导出
python scripts/memory_cli.py health
python scripts/memory_cli.py snapshot --label 首次验证
python scripts/memory_cli.py export

# 5. 一键验收自检（覆盖五场景冒烟）/ 内部自测（七项）
python scripts/memory_cli.py verify
python scripts/memory_cli.py selftest
```

预期：`verify` 全部通过（长会话一致性、噪声隔离、优先级、冲突处理、效率可控五项），`selftest` 7/7 通过，`health` 输出 0-100 评分且无红色告警。详细验收标准见 `references/05-验收与验证.md`。
