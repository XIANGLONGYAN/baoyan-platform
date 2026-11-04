# 数据源与采集命令

## 0. 优先用脚本，别手写（scripts/ 已固化以下全部逻辑）

| 脚本 | 作用 |
|:--|:--|
| `scripts/init_report.sh [日期]` | 算区间/周数、复制模板、建空白 pptx；已存在 pptx 则跳过 |
| `scripts/collect_wb.py --start --end --out` | 扫 WorkBuddy DB + jsonl + 自动化 → facts_workbuddy.json |
| `scripts/collect_lark.sh <start> <end> <outdir> [app_ids]` | 扫飞书 → facts_lark.json（授权过期 exit 2） |
| `scripts/parse_lark.py` | 被 collect_lark.sh 调用，也支持 --check-auth / --app-ids |
| `scripts/analyze.py --wb --lark` | 汇总指标 + 追加 history.jsonl（趋势用） |

以下第 1–6 节是脚本的**实现依据与排障手册**：脚本异常时按此排查，不要绕过脚本手写。

### ⚠ 三个已踩过的坑（脚本内已修复，勿回退）
1. **不要用 jsonl 文件 mtime 过滤**。会话文件会被持续追加（甚至几周后仍在写），mtime 漂到今天会让上周会话整个漏掉。必须按每行自带的 `timestamp` 过滤。实测：同一区间，mtime 口径 8 会话 / 内容时间口径 12 会话。
2. **不要只按 DB `last_activity_at` 过滤**。会漏掉"上周活跃、本周仍在用"的跨周长命会话。正确做法：以 jsonl 内容时间得到的活跃 sessionId 为准，再回 DB 反查元数据（含 token）。
3. **token 取 `session_usage.used`，不是 `size`**。`size` 是配额上限（如 300000 的整数），`used` 才是实际消耗。二者差约 2 倍，混用会让 token 数虚高。

### ⚠ 飞书侧两个数据缺口（报告必须注明）
- `apps +log-list` **只返回最近 50 条**，无法回溯上周完整报错分布。脚本输出 `capped=true` 表示触顶。
- 妙搭 `updated_at` 是 **UTC ISO 字符串（...Z）**，必须转 +8，否则日期差 8 小时会归错周（实测 09-08 01:12 UTC = 09-08 09:12 北京）。
- 报错分「区间内」与「区间外（多为今天）」两类，**报告里必须分开写**，不能混为一谈。

---

## 0. 环境准备（每条 Bash 都要先做）
```bash
export PATH="/usr/bin:/bin:$PATH"
```
Bash 工具缺 coreutils，必须用绝对路径：`/usr/bin/head`、`/usr/bin/ls`、`/usr/bin/grep`、`/usr/bin/tail`、`/usr/bin/mkdir`。
PowerShell 工具 stdout 未被捕获，不可用，全部走 Bash。

Python：`$PY`

## 1. 时间区间（禁止手算时间戳）
```bash
export PATH="/usr/bin:/bin:$PATH"
CURRENT=$(TZ=Asia/Shanghai /usr/bin/date +%s)
# 本周一 00:00（Asia/Shanghai）；上周一 = 本周一 - 7 天
# 用 python 取，避免 shell 日期运算出错
```
推荐直接用 Python 算区间的毫秒/秒时间戳，再传给 SQL 与 lark-cli。

## 2. WorkBuddy 数据库
路径：`~/.workbuddy\workbuddy.db`
**必须只读打开**：`sqlite3.connect('file:'+db+'?mode=ro', uri=True)`

关键表：
| 表 | 用途 | 关键字段 |
|:--|:--|:--|
| `sessions` | 会话主表 | `id, title, custom_title, created_at, last_activity_at, cwd, mode, model, expert_id, is_background_automation` |
| `session_usage` | 用量 | `session_id, used, size, credit_json` |
| `automations` | 自动化定义 | `id, name, status, rrule, scheduled_at` |
| `automation_runs` | 运行记录 | 自动化 id、运行时间、结果 |

**时间字段是毫秒时间戳**（13 位），不是秒。

示例（上周活跃会话）：
```sql
SELECT s.id, s.title, s.created_at, s.last_activity_at, s.cwd, s.mode, s.model, s.expert_id,
       s.is_background_automation, COALESCE(u.used,0), COALESCE(u.size,0)
FROM sessions s LEFT JOIN session_usage u ON u.session_id = s.id
WHERE s.last_activity_at >= ? AND s.last_activity_at < ?
ORDER BY s.last_activity_at;
```

## 3. 会话明细（jsonl）
路径模式：`~/.workbuddy\projects\d-workbuddy-YYYY-MM-DD-HH-MM-SS\*.jsonl`
按文件 mtime 过滤区间。

结构：每行一个 JSON，`type == 'message'` 时：
- `role == 'user'` → `content[]` 里取 `type in ('input_text','text')` 的 `text`
- `role == 'assistant'` → `content[]` 里取 `type == 'output_text'` 的 `text`

清理规则（必做）：
```python
t = re.sub(r'<system-reminder[\s\S]*?</system-reminder>', '', t)
t = re.sub(r'<[a-z_\-]+[^>]*>', ' ', t)
t = re.sub(r'\s+', ' ', t).strip()
# 再剥掉 "Note: Prefer using absolute paths..." 之类的系统注入前缀
```
工具调用次数：统计 assistant 消息中工具调用块的数量，或按工具名计数。

## 4. 自动化
```sql
SELECT name, status, rrule, scheduled_at FROM automations;
SELECT * FROM automation_runs ORDER BY rowid DESC LIMIT 20;
```
**重点输出**：status == 'PAUSED' 的、从未运行过的、上周运行 0 次的。这是高频问题。

## 5. 飞书 lark-cli
先查状态：`lark-cli auth status --json`（v1.0.95）
过期则重新授权：
```bash
lark-cli auth login --scope "docx:document:readonly docs:document.content:read drive:drive.metadata:readonly wiki:node:retrieve wiki:node:read base:app:read base:table:read base:record:read sheets:spreadsheet:read minutes:minutes.search:read minutes:minutes.artifacts:read vc:note:read im:message:readonly im:chat:read task:task:read spark:app:read search:docs:read" --no-wait --json
```
返回 `verification_url` / `device_code`。生成二维码（**必须先 cd 到工作目录，`--output` 只接受相对路径**）：
```bash
cd <工作目录> && lark-cli auth qrcode "<verification_url>" --output lark-qr.png
```
present_files 给用户 → 等用户说已授权 → 完成登录：
```bash
lark-cli auth login --device-code <device_code> --json
```
`search:docs:read` 容易漏，第一次申请务必带上，否则云文档搜索会失败。

采集命令：
```bash
# 妙搭应用
lark-cli apps +list --ownership all --page-size 50 --as user --format json --jq '.data.items[] | {name, app_id, updated_at, status}'

# 应用 ERROR 日志（字段名是 body / timestamp_ns，不是 message / time）
lark-cli apps +log-list --app-id <id> --level ERROR --as user --format json

# 妙记（owner 与 participant 两种口径都查）
lark-cli minutes +search --start <YYYY-MM-DD> --end <YYYY-MM-DD> --owner-ids me --page-size 30 --as user --format json
lark-cli minutes +search --start <YYYY-MM-DD> --end <YYYY-MM-DD> --participant-ids me --page-size 30 --as user --format json

# 云文档（秒级时间戳）
lark-cli drive +search --edited-since <秒> --edited-until <秒> --page-size 20 --as user --format json
```
日志按天统计：`datetime.fromtimestamp(int(it['timestamp_ns'])/1e9, tz+8)`。

## 6. slidep 命令链
```bash
slidep create "XXX.pptx"
slidep lint "XXX.pptx" --dsl-file "slides/NN.slide.md" 2>/dev/null | grep -a -o '{"ok".*'   # diagnostics 必须为 []
slidep upsert-dsl "XXX.pptx" --dsl-file "slides/NN.slide.md"                # 追加新页
slidep upsert-dsl "XXX.pptx" --dsl-file "slides/NN.slide.md" --page-index 5 # 替换第 6 页（0 起）
```
坑：
- lint 原始输出被 "couldn't load font 微软雅黑" 警告刷屏，必须 `2>/dev/null | grep -a -o '{"ok".*'`
- 替换页忘带 `--page-index` 会变成追加，页数悄悄变多，交付前用 zipfile 数 `ppt/slides/slideN.xml` 校验
- slidep 渲染环境无微软雅黑，会回退 Sans，但 pptx 内保留字体名，PowerPoint 打开正常
- 常见报错 `child-containment`：子元素超父容器 → 缩字号 / 缩短文案 / 加高容器
