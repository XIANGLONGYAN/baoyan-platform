# 小红书查询模块 v0.1

更新：2026-10-29。定位：**共用一个小红书采集账号的模块**，把一次有边界的查询做成可复用的业务 API。已接入有网站账号的工作台，任务按注册用户隔离；内部脚本 API 仍采用单操作者身份。2026-11-03香港MCP/浏览器已部署，操作者本机扫码后授权同步登录状态，服务器真实搜索与正文读取通过；关键词采集已开放，网页及Codex整理验收进展见项目状态。持续订阅与逐用户小红书账号绑定尚未实现。网页启动方式见[前端说明](../../../../../frontend/README.md)。

本模块集中保存[小红书 MCP 连接器](connector/README.md)、研究 Skill、查询流程、后台队列和任务保存代码。底层采集由锁定的第三方 `xpzouying/xiaohongshu-mcp v2.7.3` 执行；不是小红书官方 API。本模块只开放登录检查、搜索和正文读取，不提供发布、评论、私信等操作。

## 这一版能做什么

| 入口 | 请求 | 执行与结果 |
| --- | --- | --- |
| 确定参数采集 | `mode=collect`、非空 `keywords` | 逐个关键词搜索，读取可用的前若干篇，保存结构化来源；默认不调用模型，`answer=null` |
| 采集后总结 | `mode=collect`、`summarize=true` | 完成上面的采集后，只让模型总结已取得的正文，不允许总结阶段额外采集 |
| 自然语言调研 | `mode=research`、非空 `question` | 加载 Skill，让模型在预算内选择搜索和读取工具，保存来源并生成带引用的回答 |

`school`、`discipline`、`phase` 是可选上下文。`collect` 使用调用方传入的确切关键词，不会自动把这些字段拼入关键词；`research` 会把它们交给模型组织查询。`research` 总会尝试生成回答，不受 `summarize=false` 影响。

结果中的 `sources` 来自工具实际返回的数据，`answer` 是模型对这些资料的整理。即使模型失败、部分帖子打不开或任务被取消，已经保存的资料也可以单独交给其他工作流使用。

## 组成与运行边界

```text
网页 / 调用脚本 / 保研工作流
            │ HTTP + Bearer token
            ▼
FastAPI 业务 API :18080 ── SQLite 任务快照
            │
       Huey SQLite 队列
            │
            ▼
独立 worker（一次一个任务）
            │ 查询流程 + Skill + 可选模型 API
            ▼
现有 Python 连接器 ── MCP :18060 ── 小红书浏览器服务
```

- **业务 API** 接收需求、鉴权、创建任务、提供进度与结果、处理取消。
- **MCP** 是后台操作小红书的工具通道，登录凭据不会通过业务 API 返回给调用方。
- **Huey `SqliteHuey`** 负责持久队列和消费机制。本项目只增加领域状态、预算、恢复和取消规则，没有自建队列调度器。
- **SQLite 任务库** 保存请求、归属、进度、来源和结果，与 Huey 队列库分开。任务库采用 WAL 和短事务。
- **内部脚本账号**固定为 `owner_id="internal"`，持有本机 API 令牌的脚本共享该身份的历史。**网页账号**由 `baoyan.web` 注入已验证用户的 UUID，所有 list/detail/cancel/幂等查询按此身份检查，网页服务不挂载内部令牌路由。两种入口复用业务 APIRouter、任务库及同一个小红书登录状态；旧内部记录不自动转给注册用户。网页最多每人 2 个、全站 20 个等待/运行任务。

选择 Huey + SQLite 是本机单进程消费阶段的取舍：无需另外运行 Redis，采用现成的任务机制。Celery/Redis、PostgreSQL、LangGraph 检查点等留待并发、多主机或分步恢复需求出现时评估。详见[本轮决策](../../../../../docs/adr/0002-xhs-research-v01.md)。

## 代码位置

```text
backend/src/baoyan/modules/xiaohongshu/
├── connector/              # MCP接入、模型工具桥接及上游服务管理
│   ├── client.py
│   ├── model.py
│   ├── service.py
│   └── upstream.json
├── research/               # 完整查询流程及Skill加载
│   ├── engine.py
│   └── skill.py
├── api.py                  # FastAPI 路由、鉴权及模型配置检查
├── cli.py                  # init / serve / export-openapi
├── settings.py             # 私有目录、API 令牌、内部 owner
├── schemas.py              # 实际请求、结果及状态的唯一模型来源
├── evals/                  # 尚未执行的采样计划和质量验收情境
├── skills/xhs-research/
│   └── SKILL.md            # 保研资料查询与总结的方法
├── store.py                # SQLite 任务快照和原子状态变化
├── queue.py                # Huey 队列接入
└── worker.py               # 独立消费入口、单实例锁、取消和超时

backend/examples/xhs_task_api.py   # 通过 HTTP 提交任务及轮询结果
backend/tests/test_xhs_research_*  # 合成数据与离线行为验证
```

[通用连接器](connector/README.md)仍可单独使用；API与worker的代码和启动说明都在本模块内。

按功能聚合代码，不表示必须启动一个独立微服务。同一模块内部用普通Python调用连接器与查询流程，外部调用者使用业务API。今后只有出现明确的跨模块复用，才将相同代码提取为公共组件。

目录迁移已通过189项回归测试，包括旧队列消息兼容、数据路径与服务启动入口检查。Python导入统一使用 `baoyan.modules.xiaohongshu`。原 `baoyan.xhs_research` 和 `baoyan.connectors.xiaohongshu` 不再保留第二套实现；三个 `baoyan-xhs*` 命令、HTTP接口和 `var/` 数据位置不变。`scripts/xhs_service.py` 是兼容启动入口，服务管理实现位于 `connector/service.py`。Huey消息保留旧的内部序列化标识，已有排队任务仍可读取。升级时停止旧API/worker，更新安装后按下文启动；运行中任务仍按原规则记为中断，不会自动重放。


## 安装与配置

以下命令均从**仓库根目录**运行。需要 Python 3.12+、uv、curl；当前 worker 的文件锁支持 macOS/Linux，本地 MCP 安装脚本支持 macOS ARM64/Linux AMD64。

```bash
uv sync --project backend --extra api --extra model --frozen
```

首次使用时，把仓库根目录 `.env.example` 复制为 `.env`；已有 `.env` 时保留原配置。`.env` 和 `var/` 不提交到 Git。若本机证书影响 uv 下载，可加 `--native-tls`，不要关闭 TLS 校验。

| 配置 | 默认值 / 用途 |
| --- | --- |
| `XHS_APP_DATA_DIR` | 仓库的 `var/xhs-app`；API 和 worker 必须使用同一个目录 |
| `XHS_API_KEY` | 可留空，自动生成私有 `var/xhs-app/api_token`；自定义需 32–512 个无空白 ASCII 字符 |
| `MODEL_API_BASE` | 模型服务的 Chat Completions 兼容入口；远程地址必须为 HTTPS |
| `MODEL_NAME` | 支持工具调用的模型 ID |
| `MODEL_API_KEY` | 模型密钥，仅存服务端环境或本机 `.env` |
| `XHS_CONNECTOR_BASE_URL` | `http://127.0.0.1:18060` |
| `XHS_CONNECTOR_TOKEN_FILE` | 本地连接默认自动读取 `var/xhs-mcp/auth_token` |
| `XHS_TIMEOUT_SECONDS` | 单次 MCP 调用超时，默认 180 秒；另有任务总时限 |

模型三项配置未填写或格式无效时，`research` 和 `collect + summarize` 提交返回 HTTP `503 / MODEL_NOT_CONFIGURED`。`collect + summarize=false` 不依赖模型，仍可验证真实采集。配置有效只表示形式检查通过，不代表服务额度、模型兼容性或实际响应已经验证。

调研页从服务端取得可选模型，并在提交时保存所选模型。DeepSeek Flash 使用官方模型 ID `deepseek-flash`，优先采用服务端 `DEEPSEEK_API_KEY`，也可复用官方 DeepSeek 地址下已有的 `MODEL_API_KEY`。服务端显式设置 `XHS_OPENAI_ENABLED=1` 且提供 `OPENAI_API_KEY` 后，页面会显示 GPT-6.2 Sol 试用选项，通过 OpenAI Responses API 运行。API 和 worker 需要一致的模型配置。关键词采集仅在选择生成总结时调用模型。

幂等重试把省略的 `model_choice` 与显式 `null` 视为同一个默认请求，也能重放模型选择上线前及过渡版本保存的请求。显式指定的模型参与幂等比较。

业务 API 令牌、MCP 令牌、小红书登录 Cookie、模型密钥是四种不同信息，不应互换。`init` 只输出目录和令牌来源路径，不打印令牌内容。

```bash
uv run --project backend --extra api --extra model --frozen --env-file .env baoyan-xhs-api init
```

默认私有数据如下：

```text
var/xhs-app/
├── api_token        # 未设置 XHS_API_KEY 时自动创建
├── tasks.sqlite3    # 请求、任务状态、来源、结果
├── queue.sqlite3    # Huey 执行队列
└── worker.lock      # 同一目录仅允许一个 worker
var/xhs-mcp/          # 原有 MCP 程序、凭据及本地运行状态
```

这是本地文件持久化，尚无管理页面、数据保留策略、在线迁移或自动备份。不要让不可信进程写入这些文件。

源码开发时默认 `var/` 定位到仓库根，不依赖当前终端目录或Python包的层数。若单独安装wheel且没有源码仓库，默认使用启动时工作目录下的 `var/`；部署时应显式设置 `XHS_APP_DATA_DIR` 和 `XHS_RUNTIME_DIR` 到私有目录。

## 启动三个服务进程

**1. 启动 MCP 服务并完成登录。** 该脚本启动受管理的后台进程；已安装则不必重复 install。

```bash
python3 scripts/xhs_service.py install
python3 scripts/xhs_service.py start
python3 scripts/xhs_service.py status
uv run --project backend --frozen --env-file .env baoyan-xhs login
uv run --project backend --frozen --env-file .env baoyan-xhs status
```

`login` 输出二维码文件路径，操作者用小红书 App 扫码确认。需以 `status` 返回 `logged_in` 为准；二维码过期、验证或掉线由操作者处理。首次启动可能下载内置浏览器，`starting` 不是已就绪。

**2. 在一个终端运行业务 API：**

```bash
uv run --project backend --extra api --extra model --frozen --env-file .env baoyan-xhs-api serve
```

默认监听 `127.0.0.1:18080`；当前 CLI 只允许回环绑定。访问 `http://127.0.0.1:18080/health` 只能确认 API 进程响应，不能证明 worker、小红书登录或模型可用。

**3. 在另一个终端运行 worker：**

```bash
uv run --project backend --extra api --extra model --frozen --env-file .env baoyan-xhs-worker
```

API 与 worker 都需要加载同一份 `.env`。只启动 API 时任务会保持 `queued`。当前一次只执行一个任务，重复启动使用同一数据目录的 worker 会明确报错。API/worker 在各自终端按 Ctrl+C 停止；MCP 使用 `python3 scripts/xhs_service.py stop` 停止。

## 通过 API 使用

打开 `http://127.0.0.1:18080/docs` 查看 Swagger UI。在本地编辑器打开 `var/xhs-app/api_token`，将令牌填入 **Authorize** 的 Bearer 字段；若设置了 `XHS_API_KEY`，使用该值。不要把真实令牌写进 README、聊天或提交记录。所有任务接口均需 `Authorization: Bearer <令牌>`；健康检查与接口文档可直接查看。

| 接口 | 行为 |
| --- | --- |
| `POST /api/xhs/tasks` | 创建任务，HTTP 202，返回完整 `TaskRecord` 和 `Location` 响应头 |
| `GET /api/xhs/tasks?limit=20` | 按新到旧列出当前操作者任务；默认 20，允许 1–100 |
| `GET /api/xhs/tasks/{id}` | 查询任务快照，包括执行中的已有来源 |
| `POST /api/xhs/tasks/{id}/cancel` | 请求取消，返回最新任务快照 |
| `GET /api/xhs/capabilities` | 返回模型配置是否有效；仅配置格式检查，不证明模型、MCP或worker在线 |

以下为**合成请求示例**，不是已经执行的调研：

```json
{
  "mode": "collect",
  "keywords": ["示例学院 新闻传播 保研 面经"],
  "school": "示例大学",
  "discipline": "新闻传播",
  "phase": "面试准备",
  "summarize": false,
  "limits": {"max_searches": 1, "max_notes": 3, "timeout_seconds": 300}
}
```

自然语言入口使用 `{"mode":"research","question":"帮我整理示例大学新闻传播的保研面试经验","limits":{"max_notes":3}}`。请求中的额外未知字段会被拒绝。可选 `Idempotency-Key` 请求头允许 1–128 字符：同一操作者、同一键、同一规范化请求返回原任务，不重复入队；键对应不同请求返回 409。首次及重放响应都有 `Idempotency-Replayed` 标记。若要重新执行一个已经结束的任务，应使用新键或不传键。

提交和轮询也可直接用仓库内的 HTTP 调用示例，它会在本地读取 API 令牌，不需要另装专用客户端 SDK：

```bash
uv run --project backend --extra api --extra model --frozen --env-file .env python backend/examples/xhs_task_api.py --mode collect --keyword '你的关键词' --max-notes 3
uv run --project backend --extra api --extra model --frozen --env-file .env python backend/examples/xhs_task_api.py --mode research --question '你的调研问题' --max-notes 3
```

`--keyword` 可以多次指定；另支持 `--school`、`--discipline`、`--phase`、`--summarize`。默认轮询到终态，最长等待本次任务时限加 60 秒；等待结束不取消后台任务。`--no-wait` 只提交并返回任务信息。停止调用脚本或关闭网页不会取消后台任务；需要显式调用取消接口。

下面是**合成返回示例的关键字段摘录**；实际 `TaskRecord` 还包含完整请求、owner、时间戳、错误和取消标记。`example_note_1` 是测试占位值，不对应真实小红书笔记。

```json
{
  "id": "synthetic-task-id",
  "status": "succeeded",
  "stage": "succeeded",
  "result": {
    "answer": null,
    "sources": [{
      "note_id": "example_note_1",
      "title": "合成面经示例",
      "source_url": "https://www.xiaohongshu.com/explore/example_note_1",
      "queries": ["示例学院 新闻传播 保研 面经"],
      "fetched_at": "2026-10-06T06:00:00+00:00",
      "detail_read": true,
      "text": "这里是用于说明接口的合成正文。",
      "text_truncated": false,
      "image_urls": [],
      "images_read": false,
      "published_at_raw": null,
      "detail_error": null
    }],
    "warnings": [],
    "counts": {"searches": 1, "notes_read": 1, "model_rounds": 0, "tool_calls": 3},
    "skill": null,
    "coverage": "仅本次关键词搜索的有限结果；图片内容未识别，不代表平台全部相关信息。"
  }
}
```

上面的 `source_url` 是不含访问参数的合成示例。真实搜索或读取在上游返回笔记级 `xsecToken` 时，原文链接为 `https://www.xiaohongshu.com/explore/<笔记ID>?xsec_token=<token>&xsec_source=pc_search`。没有这对参数时，小红书网页通常不能直接打开笔记。

## 来源、Skill 与答案

[SKILL.md](skills/xhs-research/SKILL.md)指导关键词拆解、相关性判断、经验与政策区分、年份缺失处理和来源引用。应用从固定包内路径读取它，通过 `skill_instructions` 真正注入模型请求；每个使用模型的任务记录 `result.skill.name` 和 SHA256。该哈希对应本次加载的 Skill 字节，不是模型或结果的质量评分。纯采集任务不运行 Skill，`skill=null`。

模型回答最多接受 32,000 字符。模型使用 `[source:NOTE_ID]` 标记引用，后端仅接受本次实际读取且正文非空的来源，并将标记转成 Markdown 来源链接。引用未知/未读笔记、缺少有效引用或出现本次未核验的网址时，不发布该回答；已经取得的来源仍保留。这个检查验证出处存在，**没有自动证明每句结论被正文支持**；内容质量需要后续人工抽查。

搜索得到的 `note_ref` 与访问 token 只在当前连接内使用，不能作为永久数据库 ID。一个任务在同一连接内完成搜索与详情读取，任务保存稳定 `note_id`、来源链接和实际资料。未来再查新内容需重新搜索，不用旧临时引用恢复。

当前结果边界：

- 只取得当前搜索页中的有限结果，不承诺平台全部信息；按 `note_id` 在本任务内去重，尚无跨任务更新比较。
- `detail_read=false` 表示仅发现候选，不能据其标题推断完整正文；`detail_error` 记录读取失败代码。
- `published_at_raw` 保留上游原始发布时间，可能缺失或类型不同；它不等于经历对应的申请年份。抓取时间 `fetched_at` 为 UTC ISO 时间。
- 每篇正文最多保存 16,000 字符，截断由 `text_truncated` 明示；最多保存 20 个图片链接，尚无 OCR、图片视觉理解或图片归档。
- `images_read` 始终为 false。本模块不采集评论；连接器的额外能力不会自动成为研究模块的能力。
- 链接可能随站点权限、访问参数或页面变化而失效；保存成功不等于未来永远可公开访问。

## 统一检索使用的采集队列

统一检索和原小红书任务使用同一个任务数据库和单消费者。每个账号最多同时有 2 个等待或正在运行的任务，全站最多 20 个，内部 API 的 `internal` 身份也使用这两个限制。已满或等待上限到达时，统一检索提示采集队列繁忙，并继续展示其他来源的结果。查询动作和读取上限与同步适配器相同。

临时证据任务不进入用户历史、任务详情或素材库索引。接收方取回终态时删除临时任务。已失联且排队超过 3 分钟的任务不会启动采集，未取回的终态由 worker 定期清理。独立调研历史按原逻辑保存。

## 状态、预算和恢复

任务状态为 `queued → running → succeeded / partial / failed / cancelled / interrupted`。`stage` 是当前步骤提示，如 `searching`、`reading`、`researching`、`summarizing`，不等于精确百分比。

| 情况 | v0.1 行为 |
| --- | --- |
| 取消排队任务 | 立即记为 `cancelled`，worker 不再执行它 |
| 取消运行任务 | 持久化 `cancel_requested=true`，stage 为 `cancelling`；worker 协作取消并保留已存来源；已发往上游的请求不保证被远端立即中止 |
| 部分步骤失败 | 已有可用资料时通常为 `partial`，保留 `warnings` / `error`；工具失败或候选不可读且未取得正文时为 `failed` |
| 搜索合法返回空列表 | `collect` 所有完成的查询均成功但无候选时为 `succeeded` 并带 `NO_RESULTS` 提示（已有其他警告则为 `partial`）；`research` 无候选时为 `partial`，不发布无依据的研究结论 |
| 登录检查不确定 | 明确 `not_logged_in` 才以 `LOGIN_REQUIRED` 停止；检查超时或 `unknown` 保留 `LOGIN_CHECK_UNAVAILABLE` 警告并继续有限搜索，不据此强行认定掉线 |
| 达到任务时限 | 有已存来源时 `partial`，否则 `failed`，错误为 `TIME_LIMIT`；候选来源不一定已读正文 |
| API 进程重启 | 数据不丢失；已启动的独立 worker 可继续执行 |
| worker 中断后重启 | 原 `running` 记为 `interrupted`，已请求取消的记为 `cancelled`；保留最后快照，不自动重放外部采集或模型调用 |
| 排队记录尚未入队或队列重复 | worker 启动时重新加入仍为 `queued` 的任务；数据库原子认领防止同一任务重复执行 |

不是逐步骤断点续跑。要继续已中断任务，当前应新建任务；预算和模型请求可能重新发生。启动恢复必须在 worker 独占锁内完成，不能额外开消费者跳过本项目入口。

| `limits` 字段 | 默认 / 允许范围 | 计数规则 |
| --- | --- | --- |
| `max_searches` | 3 / 1–5 | 实际关键词搜索尝试；失败也消耗 |
| `max_notes` | 5 / 1–20 | 全任务详情读取尝试上限；失败也消耗，重复已读笔记复用本任务结果 |
| `max_model_rounds` | 6 / 1–12 | 模型请求轮次上限；纯采集为 0 次 |
| `max_tool_calls` | 12 / 1–30 | 包括登录检查、无效工具/参数尝试在内的工具请求上限 |
| `timeout_seconds` | 300 / 10–900 | worker 开始执行后的总时限，不包含排队等待 |

`counts.notes_read` 只统计成功读取的不同笔记，可能小于已消耗的详情尝试额度。每个搜索最多返回 `max_notes` 个候选，因此 `sources` 数量可能多于已读篇数。预算不保证每个关键词都读满指定篇数；模型额度费用也尚未按 token 或金额精确统计。

## 验证与当前证据

```bash
uv run --project backend --extra api --extra model --frozen pytest
uv run --project backend --extra api --extra model --frozen --env-file .env baoyan-xhs-api export-openapi --output var/generated/xhs-openapi.json
```

离线测试使用合成数据、临时数据库和替身工具/模型，覆盖流程、引用、预算、权限、持久化、幂等、取消、重启恢复与队列接入。实际接口由 Pydantic 模型和 FastAPI 路由生成，可从服务的 `/openapi.json` 获取；`var/generated/xhs-openapi.json` 是按需导出的文件，不提交到Git。旧接口草案已删除。

2026-10-06 本轮开发验证：186项测试通过，包含合成资料的API→队列→执行器→结果流程，以及真实本机API/worker进程的连接失败记录和API重启查询。Skill格式校验、OpenAPI生成一致性、独立安装wheel后的Skill资源加载与API启动均通过；没有把这些验证当成真实模型效果验收。

2026-10-06 的既有底层实测完成了登录、3 条搜索结果和 1 篇详情读取（159 字正文、9 张图片链接）。这证明连接器当时可用，**不等于本轮新 API、Skill 和真实模型的闭环已验收**。本轮先完成开发和离线验证；模型尚未配置，后续与操作者一起完成真实 API 闭环和内容抽查。

建议后续联合验收：先用 `collect` 获取 3 篇并核对正文及来源，再配置模型测试自然语言调研与仅总结；另检验取消、退出后查历史、部分读取失败及 worker 重启后的状态。[合成质量评测情境](evals/v01_cases.json)覆盖目标院校/年份不匹配、经验冲突和来源内嵌指令；这些情境尚未在真实模型上执行，不能视为效果评测已通过。

## 后续迭代

1. **信息质量**：图片 OCR/视觉读取、图片级出处、年份和专业的结构化抽取、人工评测样本；先解决图文面经的关键信息缺口。
2. **持续关注**：保存关注条件、检查频率、跨任务去重、内容版本与新增变化；按变化触发保研工作流，明确有限搜索的覆盖边界。
3. **网页工作台**：已有需求输入、任务进度、来源查看、历史和停止任务；后续接入新的业务模块、完善真实使用反馈及跨功能交互。
4. **多用户与账号**：真实身份、资源隔离、账号绑定/账号池、并发与配额、凭据生命周期；当前的共享内部 owner 不能直接作为此能力。
5. **运行可靠性**：可观测性、数据保留与删除、迁移/备份、按步骤持久恢复及外部调用幂等；再评估 PostgreSQL、独立队列服务或图执行框架。
6. **平台复用**：导师、材料、面试等需求落地时再提取相同职责，不据此固定整个产品的模块数量。
# 线上启用状态

`XHS_COLLECTION_ENABLED=0` 时，采集和智能调研的新任务均返回503，不入队；历史仍可查看。网页显示“采集服务尚未启用”并禁用提交，避免在尚未部署/登录MCP时制造失败任务。默认值1用于兼容已有本机验证环境；新香港部署显式设为0，完成云端采集器、扫码登录、worker和模型联合验收后再启用。此开关表示运营者是否启用功能，`/capabilities`仍只描述配置，不保证外部服务的即时健康状态。

## 香港采集器与可选Codex整理（2026-11-03）

服务器已有工作台后，管理员可以执行：

```bash
python3 scripts/deploy.py prepare-xhs
python3 scripts/deploy.py prepare-codex
```

前者复用锁定v2.7.0，安装浏览器依赖，设置固定的私有AUTH_TOKEN和Cookie路径，启用仅监听127.0.0.1:18060的systemd服务；不会自动打开采集开关。后者从官方npm分发安装固定Codex CLI0.166.0及伴随资源，验证SHA512/ELF/版本；不自动登录或修改模型选择。上游API仅由后端调用，网页不暴露MCP端口或账号登录状态文件。

本次香港的未登录访问重定向rednote.com，国内站二维码未能返回；已在本机扫码，并取得用户明确授权后，将本项目采集器的登录状态私密同步到香港，实际登录检查和正文读取通过。仅看到cookies.json存在不能判断已登录。失效后需要操作者重新核验与扫码，不对访问限制做无限重试。

Codex是可选的可信团队内测整理引擎；基础搜索、正文和保存不依赖任何模型。配置示例：

```dotenv
MODEL_PROVIDER=codex
CODEX_BINARY=/srv/yanluai/tools/codex
CODEX_TIMEOUT_SECONDS=120
# MODEL_NAME可留空，使用Codex默认模型；此模式不要求API地址或API Key。
```

操作者先在执行机器以服务用户完成官方Codex登录，例如 `runuser -u yanluai -- /srv/yanluai/tools/codex login --device-auth`，由本人在官方页面完成授权。登录由CLI管理，应用不读取/复制认证文件；共用操作者的Codex额度。当前适用于closed团队内测，生产invite模式会拒绝该配置。官方支持的自动化方式见[非交互调用](https://learn.chatgpt.com/docs/non-interactive-mode#authenticate-in-automation)；账号授权与实际调用仍需单独验证。

CodexChatClient只返回回答或结构化工具提议，真实小红书调用继续由现有Python允许列表、预算、来源记录与引用检查执行。Codex在临时目录使用只读权限；shell、图像文件、apps/plugins、MCP、web和子Agent工具关闭，拒绝额外权限，且不继承应用密钥。取消/超时会终止模型进程组。运行失败时保留已取得的资料，不向网页返回原始CLI/HTTP错误。

原 `MODEL_PROVIDER` 留空或API方式继续使用既有Chat Completions配置，不绑定具体厂商。capabilities仍仅描述配置，不保证登录、额度或外部服务即时可用。数据与Cookie在固定私有运行目录跨发布保留；常规备份还包含材料原文件、阅读产物和导师运行记录，认证文件另按运维流程保管，恢复机器可能需要重新登录。


## DeepSeek接入（2026-11-04）

复用既有OpenAI兼容Chat Completions接口，不新增独立服务。仅在私密后端环境填写：

```dotenv
MODEL_PROVIDER=api
MODEL_API_BASE=https://api.deepseek.com
MODEL_NAME=deepseek-flash
MODEL_API_KEY=在私密配置中填写真实密钥
MODEL_THINKING=disabled
```

MODEL_THINKING留空时不发送thinking字段；enabled/disabled仅适用于支持该字段的模型服务。DeepSeek当前默认思考开启，本轮先显式关闭，以减少内测等待；适配保留私有工具轮次所需reasoning_content，但不会将其作为网页回答返回。官方接口见[调用说明](https://api-docs.deepseek.com/)与[工具调用](https://api-docs.deepseek.com/guides/tool_calls/)。

香港服务器已验证models与基础chat请求HTTP200；升级v2.7.0后，真实HTTPS关键词总结与自主调研均succeeded，各读取1篇正文、生成有效来源回答并保存历史，均无警告。关键词总结使用1轮模型，自主调研使用4轮。后续运行状态以[项目状态](../../../../../docs/project-state.md)为准。Codex为可选适配，本轮不依赖其服务器登录。API配置不影响同事模块现有独立DEEPSEEK_*配置；发布与密钥更新均保留用户数据库及登录会话。

2026-11-08故障记录见[搜索安全验证故障](../../../../../docs/xhs-search-incident.md)。平台验证、明确登录、搜索超时和频率限制分码处理，失败不等于无相关笔记；完整本人扫码/正文及网页验收状态见故障记录。

### 登录失效后继续原任务

关键词采集和智能调研使用同一个恢复入口。仅原任务所有者可操作。账号明确恢复登录后，系统可以将该任务用原 ID 和原设置重新排队一次。重排之前保留旧结果。取消恢复后停止该任务，已经收集的结果仍可查看。实际重新执行由原采集及调研流程接手。

本地隔离演示要求独立的工作台账号库、任务库和采集器 Cookie。将 `XHS_MCP_URL` 与 `XHS_RECOVERY_DEMO_MCP_URL` 同时设置为隔离采集器的同一非默认回环端口，并把 `XHS_RECOVERY_DEMO_OWNER_ID` 设置为该演示操作员的工作台账号 UUID。操作员打开登录失效任务时，工作台内会自动呈现由小红书采集器取回的二维码。在弹窗内可随时获取新二维码，扫码成功则自动重排任务。关闭弹窗可稍后重新打开；页面的「取消本次恢复」取消原任务。浏览器只在弹窗打开时检查登录状态。

演示工作台用一个网页进程服务同一个隔离采集器。该进程只在当前扫码窗口内保留二维码，同一账号的多个标签页和任务默认读取当前二维码。点击「获取新二维码」会向上游换码，同时刷新同一张旧码的请求共用一次换码结果。上游会结束上一张码的扫码等待，请扫描最新显示的码。账号和任务权限在每次请求时核验。已进入重排的原任务从同一数据库读取任务状态及重排标记，迟到的登录检查不会把任务退回扫码前。

团队共享采集器继续由账号本人通过私有运维流程扫码。锁定的 [v2.7.3 采集器](https://github.com/xpzouying/xiaohongshu-mcp/blob/v2.7.3/service.go) 会直接保存扫码后取得的 Cookie，无法通过现有接口撤回扫码会话。公开工作台不打开演示二维码。平台要求安全验证时，由账号本人完成平台验证，再回到任务页确认恢复。

### 工作台个人采集会话

部署使用独立测试身份进行一次真实浏览器登录检查。明确返回已登录或未登录均可通过。当前页面无法确认状态时保留失败，由管理员按[发布探针交接](../../../../../docs/reports/xhs-qr-navigation.md)中的固定阶段排查，避免请求真实用户重复扫码。该诊断不改变用户接口。

供应服务将脱敏的 `xhs_session` JSON 事件写入服务日志，管理员可按服务内随机 `request_id` 串联阶段和 `elapsed_ms`：`acquire` 为实例租用，`collector_ready` 为最多 8 秒的回环端口就绪检查，`qr_lock` 为同实例二维码互斥等待，`mcp_connect` 与 `qr_fetch` 共用原有 25 秒取码时限，`qr_encode` 为返回图像编码，`response` 为回复工作台，`lease_release` 为等待调用结束。`qr_cache` 表示复用有效码，不能当作新取码。失败只记录固定异常类别，不输出异常原文、用户身份、端口、令牌、Cookie 或二维码；该日志不改变接口、超时、登录状态及扫码行为。

普通发布不会重启已运行的个人供应进程。诊断代码发布后，由管理员在合适的操作窗口执行 `sudo systemctl restart yanluai-xhs-sessions`，确认服务为 active，再按本轮复测的实际时间范围使用 `journalctl -u yanluai-xhs-sessions --since '<开始时间>' --until '<结束时间>'` 回读 `xhs_session` 阶段事件；无需重新启用个人服务，本改动也不自动重启服务。

工作台连接窗口在搜索前通过以下接口使用当前账号的个人采集器，账号从工作台登录态取得。取码和确认都无需创建任务。

| 接口 | 用途与返回 |
| --- | --- |
| `POST /web-api/xhs/connection/status` | 实时检查，也用于扫码后确认。返回 `status`，取值 `logged_in`、`not_logged_in` 或 `unknown`。同账号已有检查时返回 429 和 `Retry-After`，上游检查失败返回 503。 |
| `POST /web-api/xhs/connection/qr` | 初次获取或重开时复用至少剩余 15 秒的当前码，主动换码时带 `?replace_qr=<当前 qr_id>`。返回 `qr_id`、base64 PNG `image` 与 Unix 秒 `expires_at`。采集器返回的码不足 15 秒时提示重新获取。空图时再次调用状态接口。 |

两个请求都沿用工作台 POST 身份和来源校验。工作台未启用个人采集器时返回 503 和 `PERSONAL_SESSIONS_UNAVAILABLE`。任务恢复窗口和连接窗口共享同一账号的码与探测限额。

Linux 部署的 Web 与 worker 使用同一私有 Unix socket。采集器供应进程按工作台认证账号或持久任务的 owner 分配回环实例，每个实例使用独立随机令牌。Cookie 保存在 `/var/lib/yanluai-xhs-sessions/<owner 的 SHA-256>/cookies.json`。该目录只允许服务账号访问。账号首次采集时才启动实例。关闭进程或发布后，下一次按需启动会读取原 Cookie。

启用前由管理员一次性安装项目锁定的 Linux 采集器和浏览器依赖（现有 `prepare-xhs` 部署命令），部署本版后运行 `python3 /srv/yanluai/current/scripts/deploy.py enable-xhs-sessions`。命令先用服务账号实际租用个人采集器并执行浏览器登录检查，成功后写入专属配置，重启 Web 和 worker，检查两者实际加载的 socket 并再次探测。首次启用失败会撤销切换。旧站点普通升级保留原有路由；显式启用后每次发布复核实际租用结果。可在供应服务的 systemd override 设置 `XHS_SESSION_LIMIT`，范围为 1 到任务全局上限，默认使用任务全局上限。用 `systemctl status yanluai-xhs-sessions` 检查服务。单独启动开发进程时，给供应端、Web 和 worker 配置同一个 `XHS_SESSION_SOCKET`；供应端另需 `XHS_SESSION_BINARY` 和 `XHS_SESSION_ROOT`。旧共享账号的 Cookie 不迁入私人目录。

达到资源上限时返回繁忙。最后一个调用结束后实例至少保留 250 秒，覆盖官方码的扫码时间；后台周期性回收空闲实例并保留 Cookie。供应进程按实例复用有效二维码。原任务明确报告未登录后，工作台内弹码并检查登录；成功后沿用同一任务 ID 重排一次。

上游依据见 [v2.7.3 登录检查](https://github.com/xpzouying/xiaohongshu-mcp/blob/v2.7.3/xiaohongshu/login.go)、[扫码与详情服务](https://github.com/xpzouying/xiaohongshu-mcp/blob/v2.7.3/service.go) 和 [Cookie 路径与读写](https://github.com/xpzouying/xiaohongshu-mcp/blob/v2.7.3/cookies/cookies.go)。登录检查通过导航元素判断状态。工作台已确认登录过的个人会话若只收到“未登录”，worker 继续用本次任务的搜索核实；遇到明确登录重定向时才走恢复。超时、安全验证和限流分别报告。详情仍按搜索取得的笔记 ID 与对应访问参数读取。线上频繁掉线的具体原因还需线上证据。

#### 管理员回滚与私有状态备份

供应服务把 Cookie、已确认登录标记保存在 `/var/lib/yanluai-xhs-sessions/`，目录模式 0700，服务 umask 为 0077。发布目录切换、停止服务和回滚不会清理该目录。`/run/yanluai-xhs-sessions/` 内的 socket 以及每个运行实例的令牌只在运行期使用，重启时重建。

常规 `deploy.py backup` 收存主业务 SQLite 和 workbench.env。个人 Cookie 目录和独立启用文件 `/etc/yanluai/xhs-personal.env` 需由管理员另行处理。需要保留登录时，选择维护窗口，暂停新采集并等待在途任务结束，停止供应服务后将个人状态目录、启用文件与对应工作台账号数据库做同批加密备份，仅向受权运维开放。恢复时核对工作台账号 ID 与原库一致，私有目录恢复为 yanluai 服务用户所有、0700，Cookie 文件 0600；随后执行启用命令复验。缺少个人状态备份时，用户下次用官方码重新授权。

首次启用中途失败会移除本次新增的启用文件并重启两端，保留个人状态目录。已启用站点需要退回旧发布时，先暂停采集（在 workbench.env 设置 XHS_COLLECTION_ENABLED=0 并重启两端），停止并禁用 yanluai-xhs-sessions，将 xhs-personal.env 移出启用路径，恢复原发布及相应 unit，执行 daemon-reload 并重启 Web 与 worker。确认两端配置和运维选择的采集模式后再开放采集。保留个人 Cookie 的私有目录可用于后续重新启用。

#### 复核本地 systemd 试点

[脱敏试点记录](../../../../../docs/xhs-personal-session-pilot.json) 保存了与实际安装副本逐字节比对的源码及 unit 的 SHA-256、服务身份与沙箱属性、真实任务 ID、重排次数、公开笔记 URL、正文长度及哈希。正文为 UTF-8 编码计算 SHA-256。三次查询命中同一笔记。记录来自独立 Ubuntu WSL，使用项目锁定的 v2.7.3 二进制；仅增加 Chromium 本机依赖库的加载路径。

复现时在隔离安装的 worker unit 临时设置 `UnsetEnvironment=XHS_SESSION_SOCKET`，daemon-reload 后运行启用命令，观察首次启用失败、专属启用文件撤销、Web 和 worker 恢复运行。移除该临时设置并 daemon-reload，再次启用。使用已验证的工作台测试账号提交限读一篇的“保研 夏令营 面经”查询，在任务页扫码，核对原任务 ID、正文与重排记录；同账号再执行一次，重启 yanluai-xhs-sessions 后第三次执行。用 `systemctl show` 核对服务属性，用个人任务 API 或私有任务库回读来源。试点用真实 Web、持久 Huey 队列及独立 worker，人工扫码一次。

恢复提交在账号数据库写锁内复核会话、账号有效性及归属，并提交重排、入队。过期、退出、重置密码和停用可撤回尚未提交的恢复。任务库对状态探测采用短期租约，同一 owner 只允许一个在途恢复探测，全局最多两个；超额返回 429，原任务继续可用。对于已有正文且中途因登录或验证停止的历史记录，恢复入口也识别保存在 warnings 中的原因。

上述真人及 systemd 记录对应源码提交 `349604347f955faa86fbda67333931eaab213d81`；安装试点文件来自 Windows 工作树，记录的 11 项文件哈希按实测 CRLF 字节计算。从该提交取 Git blob 后，将 LF 换为 CRLF 即可复核。后续补丁把个人登录标记更新移至 worker 领取已授权重排的任务之后。该边界另由专属 Unix socket、实际供应进程加模拟 MCP 验证：慢探测中退出后拒绝重排，个人二维码与标记保持原值，正常恢复则由 worker 写入标记。
