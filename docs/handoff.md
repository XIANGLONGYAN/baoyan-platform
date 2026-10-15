# 项目交接与接续入口

更新时间：2026-10-15（Asia/Shanghai）。本文让没有原聊天的 AI 或开发者接续保研网页工作台。先理解用户目标与已确认取舍，再检查实际分支、代码和配置；不要根据早期提案重新搭建整个项目。

## 五分钟了解当前状态

项目面向国内保研，首批切入大三申请季学生，以网页工作台承载信息、材料、导师与面试等逐步接入的能力。用户强调精简、模块化、复用成熟项目，业务模块数量不固定。完整产品背景、视觉要求、竞品线索与已撤回方案见 [产品方向与用户决策](product-context.md)。

当前已实现网页框架、小红书信息调研模块、邮箱账号与基础个人资料，以及按网站用户隔离的任务。没有完成公开部署、真实 SMTP 邮件送达，或“网页 → worker → 小红书 → 模型总结”的完整真实联合验收。材料上传、导师推荐、模拟面试、问卷、长期记忆、成长地图和定时订阅都不能当成现成功能。

最近一个开发目标“先补基础前后端，包括注册账号和个人信息保存”已完成初版。下一步候选是与用户体验这套流程、验证真实采集与模型闭环，并准备在线协作试用；具体顺序与用户对齐，不自动扩展出其他业务模块。

## 仓库和分支

| 项目 | 本次核对结果 |
| --- | --- |
| 本地仓库 | `/Users/yanxianglong/Desktop/保研agent/baoyan-platform` |
| 上一级工作区 | `/Users/yanxianglong/Desktop/保研agent`；它本身不是 Git 仓库 |
| GitHub | 私有仓库 https://github.com/XIANGLONGYAN/baoyan-platform |
| 最新应用实现基线 | `f2ef5a6935ca700c881f11158280a99f5a21a6cb`，2026-10-08；之后的交接更新以 Git 记录为准 |
| 应用所在分支 | `feat/frontend-workbench` |
| PR | https://github.com/XIANGLONGYAN/baoyan-platform/pull/2 |
| 2026-10-15 查到的 PR 状态 | OPEN、Draft，目标 `main`，尚未合并 |

**只读取或克隆默认 `main` 会漏掉最新前端与账号工作。** 接手先运行 `git status --short --branch`、`git log -5 --oneline` 并核对 PR 当前状态。已有未提交修改时先识别其来源，避免重置或覆盖。不能仅因本文记录了旧分支名就忽略以后已经完成的合并。

本次仅整理交接和修正文档，不购买资源、部署网站或合并 PR。新 AI 需要仓库读取权限或本地文件访问；一段启动提示词本身不授予 GitHub、服务器或私有配置访问能力。

## 阅读顺序和事实来源

1. [AGENTS.md](../AGENTS.md)：仓库协作规则、模块组织、验证要求。
2. [产品方向与用户决策](product-context.md)：为什么做、先服务谁、用户已作的取舍。
3. [根 README](../README.md)：当前能力、启动入口和验证范围。
4. [架构](architecture.md)、[开发路线](roadmap.md)：当前职责与未完成方向。
5. 根据任务阅读 [前端 README](../frontend/README.md)、[账号与部署](accounts-and-deployment.md)、[账号代码说明](../backend/src/baoyan/accounts/README.md)、[小红书模块](../backend/src/baoyan/modules/xiaohongshu/README.md) 和 [底层连接器](../backend/src/baoyan/modules/xiaohongshu/connector/README.md)。

原聊天保留的产品约束已归入 product-context；接口字段以代码和实际 OpenAPI 为准。当前 README 与本次交接先于历史汇报用于判断完成状态；`docs/proposals/`、2026-10-03 架构报告和旧 ADR 描述的是对应日期的方案，不是当前功能清单。发现冲突时检查代码与提交，修正文档或明确标注待确认，不把历史候选当成新指令。

## 已实现的程序

| 部分 | 位置与职责 |
| --- | --- |
| 前端入口与布局 | `frontend/src/app/`，React、TypeScript、Vite，路由、首页、导航和共享视觉 |
| 账号页面 | `frontend/src/modules/accounts/`，注册/验证/登录/找回/重置、个人资料、会话边界 |
| 调研页面 | `frontend/src/modules/xiaohongshu/`，表单、任务进度/结果、来源、历史、停止 |
| 网页后端入口 | `backend/src/baoyan/web.py`，装配账号与按用户授权的业务路由、静态前端、Host/Origin/请求大小与认证限流 |
| 公共账号能力 | `backend/src/baoyan/accounts/`，FastAPI Users 15.0.3、Argon2、SQLAlchemy SQLite、可撤销数据库会话、基础资料、邮件 |
| 小红书模块 | `backend/src/baoyan/modules/xiaohongshu/`，connector、research、skills、API、任务库、队列与 worker |
| 共享路径定位 | `backend/src/baoyan/paths.py`，源码检出和安装包运行时路径 |
| 检查 | `backend/tests/`，后端行为测试与隔离的合成网页预览 |

实际 Python/npm 版本约束以 `backend/pyproject.toml`、`backend/uv.lock`、`frontend/package.json` 和 `frontend/package-lock.json` 为准。当前没有 Next.js、正式 PostgreSQL/Redis 部署、LangGraph 编排器或通用插件注册平台。

### 身份和接口

- 网页使用 `/web-api/auth/*`、`/web-api/account/profile`、`/web-api/xhs/*`；HttpOnly Cookie 对应数据库会话，后端注入验证且启用的用户 UUID。
- 网站用户彼此的资料与任务隔离，包括查询、详情、取消和幂等记录。个人资料保存到后端；目前不会自动成为模型调研上下文。
- 原 `/api/xhs/*` 只存在于独立内部脚本 API，通过私有 Bearer 令牌代表 `internal` 身份；公开网页应用不挂载这组路由。旧 internal 记录不自动转给新用户。
- 当前网站用户共用一份小红书采集登录状态，worker 串行执行；每人最多 2 个等待/运行任务，整站最多 20 个。这是活动任务限制，不是每日调用预算或计费。
- 浏览器的旧用户请求、查询缓存和 sessionStorage 草稿在退出/切换身份时清理；密码重置会撤销全部旧会话，已有测试覆盖与并发登录的竞态。
- 前端 `api.generated.ts` 来自实际 Python 模型/路由，`npm run api:generate` 更新，`npm run api:check` 检查。不要手工另写接口草案。HTTP 202 任务提交有 JSON 正文，204 登录/退出无正文，不能混淆处理。

账号库处于维护模式，安全和依赖维护仍是其已知定位；不要描述成自研认证，也不要无需求替换。管理员 UI、逐人邀请、短信/微信登录、修改邮箱和文档上传尚未实现。生产内测要求的是共享邀请码，不是逐人单次邀请。

### 小红书接入

底层复用 `xpzouying/xiaohongshu-mcp v2.5.5`，锁定 SHA `a5c8f7799980ba1fdd501999843eb2d17e4c9a9f`，下载与校验见 `connector/upstream.json`。这是第三方浏览器采集方案，不是官方 API。只开放登录检查、搜索、笔记正文读取，没有发布、评论和私信能力。

模块支持明确关键词 `collect`、自然语言 `research`、采集后可选总结，模型调用采用 Chat Completions 兼容接口；Skill 在 research 流程实际加载，执行同时保存来源、计数、警告和 Skill 哈希。图片只取链接，没有 OCR。

MCP 默认 `127.0.0.1:18060`，连接器目前要求 loopback HTTP；独立容器之间直接写 `http://mcp:18060` 不会自动可用。现有二进制清单有 macOS ARM64 与 Linux AMD64，云机选择 ARM 需要另外适配。`scripts/xhs_service.py` 是本机启动入口，容器化仍需处理前台进程、浏览器依赖、内部网络和信号。

同一次任务在同一 MCP 客户端连接内完成搜索与详情读取。`note_ref` 与访问 token 是临时引用，不作为持久 ID；存储稳定 note_id、来源 URL 与实际读取内容。历史上登录检查出现过上游等待页面超时；旧 Cookie 文件存在不能证明今天已登录，按模块错误处理与小样本实测定位，不盲目重试。

## 验证证据和当前运行状态

| 日期与范围 | 已有证据 | 不能据此推断 |
| --- | --- | --- |
| 2026-10-06 真实底层接入 | 登录、3 条搜索结果、读取 1 篇正文，9 张图片取得链接 | 今天登录仍有效、云端可用、图片已识别或研究质量通过 |
| 2026-10-08 后端 | 252 项测试通过，涵盖账号、隔离、生产配置/请求边界、任务状态与存储等 | 已完成公网部署或真实邮件送达 |
| 2026-10-08 前端 | 类型生成一致性、TypeScript、构建通过；浏览器注册/验证/登录、资料保存/刷新、切账号、越权任务拒绝、窄屏和合成调研验证 | 真实小红书+模型总结闭环已经完成 |
| 2026-10-15 本次交接核对 | 工作区起初干净；GitHub PR #2 仍开放草稿；本地 `.env`、三个运行数据目录和依赖目录存在 | 私有配置有效、数据已备份或服务健康 |

2026-10-15 检查未发现 18080/18060 监听进程。上次留在聊天里的 PID、终端会话、浏览器标签页和启动状态都是临时状态，后续按需重新检查和启动。本次交接没有重新运行应用测试、真实模型、真实小红书或 SMTP，不把旧测试日期更新成今天。

## 启动和继续开发

在仓库根目录安装后端依赖：

```bash
uv sync --project backend --extra api --extra model --frozen
```

在 `frontend/` 安装、核对和构建：

```bash
npm ci
npm run api:check
npm run typecheck
npm run build
```

回到仓库根目录，保留现有私有 `.env`，按 `.env.example` 只补缺失配置；不要用样例覆盖已有值。启动网页：

```bash
uv run --project backend --extra api --extra model --frozen --env-file .env baoyan-web serve
```

默认网页 `http://127.0.0.1:18080/`。注册验证和找回密码在开发模式写入 `var/accounts/outbox/*.eml`，不会发送到真实邮箱；从私有本地邮件取得链接再验证登录。真实 SMTP 在生产环境另外配置。

真实调研还需在独立终端启动 worker，以及安装/启动 MCP 并扫码确认：

```bash
uv run --project backend --extra api --extra model --frozen --env-file .env baoyan-xhs-worker
python3 scripts/xhs_service.py status
```

按连接器说明判断是否需要 install/start/login；不要因为旧状态不可用就删除整个运行目录。网页使用用户会话，内部脚本 API 如需启动则另选端口，如 `baoyan-xhs-api serve --port 18082`，避免与网页冲突。

模型只在服务端配置 `MODEL_API_BASE`、`MODEL_NAME`、`MODEL_API_KEY`；无模型时可做 `collect` 且不总结。配置存在只表示可以尝试，额度、兼容性、费用和真实回答质量另行验证。首次真实闭环采取少量关键词和笔记预算。

后端变更验证：

```bash
uv run --project backend --extra api --extra model --frozen pytest
```

前端变更按 AGENTS 完成类型/构建与必要浏览器检查。`backend/tests/web_preview.py` 提供临时库、合成资料和可见标识的 18081 预览，不调用模型或小红书，退出清理临时数据。不要把合成验收截图或三学科 pilot 计划当作真实研究评测。

## 私有数据如何接续

| 本机默认位置 | 内容 |
| --- | --- |
| `.env` | 模型、连接器、账号和邮件等私有配置 |
| `var/accounts/` | 账号/资料/会话数据库、开发签名密钥、本地验证与重置邮件 |
| `var/xhs-app/` | tasks.sqlite3、queue.sqlite3、内部 API 令牌和 worker 锁等 |
| `var/xhs-mcp/` | 上游二进制、运行状态、Cookie 与 MCP 令牌等 |

这些路径被 Git 忽略。**GitHub 中的代码交接不会同时转移账号、任务或小红书登录状态。** 同一台电脑换 AI 可以继续使用原路径；换机器需要运营者另行私下迁移配置与必要数据，并重新验证登录和文件权限。

本次只核对路径存在，没有把这些内容复制进交接文档、GitHub、聊天或备份包，也没有完成私有数据备份。SQLite 使用 WAL，应采用一致性备份方式或停服务后备份，不能只随意复制运行中的主数据库文件。保留账号数据库与任务数据库之间的用户 UUID 关系；重建账号会产生新身份，不能默认关联到原任务。

备份/迁移的具体位置、接收者和恢复验收需要另外落实。只向新 AI 提供需要的本机路径和配置字段名；不要在普通启动提示词中粘贴 Cookie、API 密钥、会话和验证链接。

## 接下来的可执行顺序

1. 先向用户复述已确认目标、当前实现与未完成项，确认理解一致；不要重新询问已确定的网页形态、大三切入、模块化与精简原则。
2. 按用户本轮意图体验或修正账号/资料流程。保持当前分支与既有私有数据，分清本机测试邮件和真实 SMTP。
3. 联合验证网页到真实采集与模型回答：先无模型的小量关键词采集，再配置模型验证带出处总结，分别记录功能、内容质量、耗时和费用。
4. 推进在线试用：向用户取得预算、域名候选和云账号准备状态，核实具体套餐；随后在真实服务器配置 HTTPS、SMTP、进程管理、持久存储、备份，云端重新登录小红书并验收。此前关于地域、价格和服务商的讨论需要购买时重新核实。
5. 新业务按实际需求接入；导师推荐、材料、模拟面试等先讨论边界，再开发一条能在网页使用的完整流程。

未确定的外部条件包括域名、云服务商与地域、预算、服务器访问方式、SMTP、模型配置与未来是否支持每用户自己的小红书账号。上一次用户表示没有域名和服务器，之后没有给出购买完成信息；不要据此替用户购买、接受条款或宣称资源已创建。

## 新聊天启动提示词

在能够访问本地项目的 AI 中，用户可以直接发送以下内容；换机器时替换路径，并先确保仓库访问权限与正确分支：

> 请接续我的国内保研 Agent 网页工作台项目。仓库在 `/Users/yanxianglong/Desktop/保研agent/baoyan-platform`。先读 `AGENTS.md`、`docs/handoff.md`、`docs/product-context.md` 和 `README.md`，再按任务读取相关组件文档并核对实际代码。检查工作区、分支和 PR #2 状态；截至交接日，前端与账号实现在 `feat/frontend-workbench`，还未合并 main。遵循精简、模块化、复用成熟项目的既有方向，保留现有实现与私有数据。先告诉我：产品目标是什么、哪些功能已完成并验证、哪些还没完成、最近工作停在哪里、你建议下一步做什么。暂不改代码或运行真实模型/采集；等我们对齐本轮工作后再继续执行。不要把开发测试邮件当真实发信，也不要把合成调研当真实研究结果。

接手是否成功，以新 AI 能独立说明上述五项、找到正确实现分支和实际代码入口为判断。不要以“我已阅读”代替内容复述。

## 后续维护

以后每次完成实质性迭代，更新相关组件 README、路线和本文中的当前状态/下一步；产品决策变化更新 product-context。记录验证日期和范围，保留已完成与未完成的区别。不要无限追加聊天逐字稿或再生成一套互相冲突的交接文档。
