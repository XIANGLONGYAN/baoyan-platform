# 当前项目状态与下一步

更新时间：2026-10-24（Asia/Shanghai）。本文是持续维护的项目状态记录，用于每轮开发和上下文恢复。先读本页当前阶段，再按需要查看产品背景、实际代码和组件说明；验证日期保留实际发生时间。

## 当前阶段与本轮工作

- **阶段目标**：在现有网页、账号和小红书模块上完成真实使用流程，推进小范围在线协作试用。
- **本轮任务**：用户已展示购买完成的阿里云 ECS，核对现有资源并转入部署准备；等待确认登录方式、域名及备案状态。当前只有记录更新，尚未连接或修改服务器。
- **2026-10-24 核对**：工作区起初干净，分支与远端同步；PR #2 仍 OPEN/Draft、未合并 main；18080/18060 未发现监听进程。
- **当前下一步**：确认 ECS 登录方式 → 只读检查架构/内存/磁盘/已有服务 → 准备受限访问的云端内测；域名与备案并行落实，再配置 HTTPS/SMTP 和公开试用。真实采集/模型闭环仍需验收，下一业务模块另行确定。
- **需要的外部条件**：ECS 已购，规格见下表；登录账号/方式、CPU 架构、域名/备案和 SMTP 尚未确认。本机模型配置检查未通过（缺失或格式无效，未发送请求）；真实模型总结前需在私有配置中补齐，小红书云端需重新验证登录。
- **本轮验证范围**：前段只读核对 Git/PR/端口与本地模型配置；后段据用户截图确认 ECS 购买信息，并查阅阿里云官方备案与安全组说明。尚未登录云机或发送模型、采集、邮件请求。

## 已有云资源

2026-10-24 用户提供阿里云控制台截图，确认已购买 ECS。下表为截图所示状态，不代表已登录服务器核验。

| 项目 | 用户截图显示 |
| --- | --- |
| 服务商/产品 | 阿里云 ECS |
| 地域 | 华东 2（上海） |
| 系统 | Ubuntu 24.04，64 位；具体 CPU 架构待登录后确认 |
| CPU/内存 | 2 vCPU / 2 GiB |
| 系统盘 | ESSD Entry，40 GiB |
| 公网带宽 | 3 Mbps |
| 实例状态 | 运行中 |

先利用现有机器做基础网页/API与串行任务验证，不据截图断言完整浏览器采集容量，也不预先要求升级。可在本机构建静态前端，降低云端构建内存需求；部署后观察浏览器和 worker 的实际内存。截图中的 IP、实例标识和账号信息不复制进版本化文档；连接参数按实际操作需要在本机/服务器私有配置中管理。

上海属于中国内地节点。根据[阿里云备案流程](https://help.aliyun.com/zh/icp-filing/basic-icp-service/user-guide/icp-filing-application-overview)，公开网站需先落实 ICP 备案；[官方场景说明](https://www.alibabacloud.com/help/zh/icp-filing/basic-icp-service/product-overview/icp-filing-requirements-for-a-regular-website)明确直接用 IP 对外提供网站也需备案。域名与备案尚待用户确认；准备期间可仅在服务器本机运行，通过受限管理连接验收，不先公开网站。

登录后先只读检查再决定部署方式。SSH 登录与安全组按实际来源配置，参考[阿里云安全组指南](https://help.aliyun.com/zh/ecs/user-guide/start-using-security-groups)。域名、HTTPS、SMTP、持久运行、备份以及云端小红书/模型连通性仍未落实。

## 五分钟了解当前状态

项目面向国内保研，首批切入大三申请季学生，以网页工作台承载信息、材料、导师与面试等逐步接入的能力。用户强调精简、模块化、复用成熟项目，业务模块数量不固定。完整产品背景、视觉要求、竞品线索与已撤回方案见 [产品方向与用户决策](product-context.md)。

当前已实现网页框架、小红书信息调研模块、邮箱账号与基础个人资料，以及按网站用户隔离的任务。没有完成公开部署、真实 SMTP 邮件送达，或“网页 → worker → 小红书 → 模型总结”的完整真实联合验收。材料上传、导师推荐、模拟面试、问卷、长期记忆、成长地图和定时订阅都不能当成现成功能。

最近一个开发目标“先补基础前后端，包括注册账号和个人信息保存”已完成初版。接下来的建议是体验并验证真实闭环、修复发现的问题，再配置在线协作试用；讨论中的顺序仍需与用户对齐。

## 仓库和分支

| 项目 | 本次核对结果 |
| --- | --- |
| 本地仓库 | `/Users/yanxianglong/Desktop/保研agent/baoyan-platform` |
| 上一级工作区 | `/Users/yanxianglong/Desktop/保研agent`；它本身不是 Git 仓库 |
| GitHub | 私有仓库 https://github.com/XIANGLONGYAN/baoyan-platform |
| 最新应用实现基线 | `f2ef5a6935ca700c881f11158280a99f5a21a6cb`，2026-10-08；之后的交接更新以 Git 记录为准 |
| 应用所在分支 | `feat/frontend-workbench` |
| PR | https://github.com/XIANGLONGYAN/baoyan-platform/pull/2 |
| 2026-10-24 查到的 PR 状态 | OPEN、Draft，目标 `main`，尚未合并 |

**只读取或克隆默认 `main` 会漏掉最新前端与账号工作。** 接手先运行 `git status --short --branch`、`git log -5 --oneline` 并核对 PR 当前状态。已有未提交修改时先识别其来源，避免重置或覆盖。不能仅因本文记录了旧分支名就忽略以后已经完成的合并。

2026-10-19 用户决定继续由当前 AI 维护项目；保留仓库中的长期产品记录和工作状态。2026-10-24 本轮核对未改变业务实现、部署或 PR 合并状态。

## 阅读顺序和事实来源

1. [AGENTS.md](../AGENTS.md)：仓库协作规则、模块组织、验证要求。
2. [产品方向与用户决策](product-context.md)：为什么做、先服务谁、用户已作的取舍。
3. [根 README](../README.md)：当前能力、启动入口和验证范围。
4. [架构](architecture.md)、[开发路线](roadmap.md)：当前职责与未完成方向。
5. 根据任务阅读 [前端 README](../frontend/README.md)、[账号与部署](accounts-and-deployment.md)、[账号代码说明](../backend/src/baoyan/accounts/README.md)、[小红书模块](../backend/src/baoyan/modules/xiaohongshu/README.md) 和 [底层连接器](../backend/src/baoyan/modules/xiaohongshu/connector/README.md)。

产品约束已归入 product-context；接口字段以代码和实际 OpenAPI 为准。当前 README 与本页先于历史汇报用于判断完成状态；`docs/proposals/`、2026-10-03 架构报告和旧 ADR 描述的是对应日期的方案，不是当前功能清单。发现冲突时检查代码与提交，修正文档或明确标注待确认，不把历史候选当成新指令。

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
| 2026-10-15 记录核对 | 工作区起初干净；GitHub PR #2 仍开放草稿；本地 `.env`、三个运行数据目录和依赖目录存在 | 私有配置有效、数据已备份或服务健康 |

2026-10-15 检查未发现 18080/18060 监听进程。上次留在聊天里的 PID、终端会话、浏览器标签页和启动状态都是临时状态，后续按需重新检查和启动。2026-10-24 仍未发现这两个端口的监听进程。本轮没有重新运行应用测试、真实模型、真实小红书或 SMTP，不把旧测试日期更新成今天。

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

这些路径被 Git 忽略。**GitHub 中的代码同步不会同时转移账号、任务或小红书登录状态。** 同一台电脑换 AI 可以继续使用原路径；换机器需要运营者另行私下迁移配置与必要数据，并重新验证登录和文件权限。

本次只核对路径存在，没有把这些内容复制进项目文档、GitHub、聊天或备份包，也没有完成私有数据备份。SQLite 使用 WAL，应采用一致性备份方式或停服务后备份，不能只随意复制运行中的主数据库文件。保留账号数据库与任务数据库之间的用户 UUID 关系；重建账号会产生新身份，不能默认关联到原任务。

备份/迁移的具体位置、接收者和恢复验收需要另外落实。只向新 AI 提供需要的本机路径和配置字段名；不要在普通启动提示词中粘贴 Cookie、API 密钥、会话和验证链接。

## 建议的近期顺序

| 顺序 | 具体工作 | 完成判断 |
| --- | --- | --- |
| 1 | 本地启动网页，用户亲自体验注册、验证、登录、资料保存和历史记录；记录问题并修正 | 关键操作顺畅，资料刷新后仍在，两个账号的数据隔离 |
| 2 | 启动 worker/MCP，重新确认小红书登录，先采集少量真实笔记，再配置模型生成带出处结果 | 网页提交到实际来源/总结打通；记录正文完整性、引用、失败、耗时和费用 |
| 3 | 根据上述结果完成当前版本验收与 PR 整理，准备进入 main | 相关检查通过，已知限制明确，按用户确认推进合并 |
| 4 | 确定实际资源并部署小范围在线试用 | HTTPS、真实验证邮件、后台持续运行、持久数据、备份恢复和云端采集通过验收 |
| 5 | 根据首轮体验选择下一业务能力 | 先讨论一个可独立使用的范围，再打通前后端；导师查找是用户已明确的痛点候选 |

这是 2026-10-24 提出的候选顺序，尚未固定新的业务模块。随后用户确认已购买上海 ECS，部署准备可以优先推进，并与真实闭环验证、域名及备案并行。现有服务器规格已记录，域名、连接方式、SMTP 和模型配置以实际提供的信息为准。

## 日常维护与上下文恢复

- 开始工作：读 AGENTS、本页当前阶段和必要产品背景，再核对实际分支/代码；只对不确定的外部条件补充询问。
- 长任务：完成一个有意义的步骤即记录进展、问题和下一步，避免只在任务结尾保存。
- 结束工作：更新有变化的组件 README、本页和必要产品决策，随对应改动提交 Git；普通讨论只记录形成的明确决定。
- 恢复上下文：从记录与实际代码恢复工作位置，旧 PID、登录状态、价格和资源配置按需重新核对。没有重新验证的结果保留原日期。

## 后续维护

以后每次完成实质性迭代，更新相关组件 README、路线和本文中的当前状态/下一步；产品决策变化更新 product-context。记录验证日期和范围，保留已完成与未完成的区别。不要无限追加聊天逐字稿或再生成一套互相冲突的状态文档。
