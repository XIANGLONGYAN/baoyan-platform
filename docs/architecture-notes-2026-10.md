# 早期架构与选型记录（2026 年 10 月）

这里记录当时的实现与备选方案。实际入口与依赖见[当前架构](architecture.md)。

更新日期：2026-10-29。网页作为产品入口，后端按业务模块组织；具体模块数量与边界继续由需求确定。当前已实现功能入口首页、工作台布局、小红书页面/模块，以及公共账号与个人资料基础，已在香港通过 https://yanluai.cn 提供团队内测，关闭注册并完成自动发布；小红书采集/模型仍未接通，显式禁用。其他业务模块尚未实现。此前七模块提案及早期参考保留其历史背景，不作为必须实现的清单。

本轮查看项目实际目录、源码和配置。下文把参考事实与我们自己的建议分开；任何项目的目录都不直接成为本产品的标准答案。

## 本轮确认的前后端边界

- `frontend/` 已采用 React、TypeScript、Vite；`src/app/` 保存布局、路由与首页，`src/modules/` 保存功能页面、模块请求和交互，`src/shared/` 保存实际复用的组件与工具。依赖版本锁在 `package-lock.json`，未预建未来功能卡片。
- `backend/src/baoyan/modules/` 保存业务能力。导师推荐、问卷等功能可以成为模块，不需要额外增加一层通用能力注册框架。模块边界按业务职责与数据责任确定，不按页面或Agent数量确定。
- `baoyan.web` 装配账号接口、按用户身份授权的小红书业务路由和前端构建文件。原模块 API 入口仍供脚本独立运行，使用内部服务令牌，不挂载到公开网页应用；两个入口不要同时占用默认端口。同一进程内的模块协作用公开 Python 函数或服务接口；跨进程才通过 HTTP，不预建通用插件运行框架。
- 模块只创建实际需要的文件：`connector/`、流程和`skills/`并非每个模块的强制模板。普通问卷的数据校验与保存可以完全用代码实现。
- 问卷若只是收集学生背景，是学生档案的一个输入方式；若包含题库、分支、版本、独立答卷和评分，则适合独立问卷模块。原始答卷与经过确认的学生档案分别保存，导师推荐读取所需档案，不直接操作问卷的数据表。
- `backend/src/baoyan/accounts/` 保存实际共用的账号、会话和个人资料实现，复用 FastAPI Users；各业务模块通过依赖获得当前用户编号，自己检查资源归属。账号和任务暂用各自的持久 SQLite 文件，API与worker同机运行；不提前搭建多层公共平台。

按用户本轮选择，已删除顶层 `tests/` 与 `infra/` 占位；顶层 `evals/` 的有效材料移到小红书模块内部。实际后端测试保留在 `backend/tests/`，`docs/` 文档保留。随后按用户确认，已清理 `contracts/` 草案、`apps/` 重复说明与旧骨架检查脚本；当时 `scripts/` 仅保留 MCP 服务启动入口；2026-10-25 增加systemd配置，2026-10-29加入实际发布/备份脚本、Caddy配置及GitHub工作流；进程单位位于 `scripts/systemd/`。

## 已采用的代码组织

用户已确认按功能模块集中组织代码。小红书实现位于 `backend/src/baoyan/modules/xiaohongshu/`：`connector/` 保存基础接入，`research/` 保存完整查询流程，`skills/` 保存研究方法，API、任务存储和后台入口在同一模块内。详见[模块 README](../backend/src/baoyan/modules/xiaohongshu/README.md)。

模块内部职责分开，代码位置集中；它们可以作为不同进程运行，不要求拆成独立仓库或微服务。跨模块使用公开服务入口；只有实际重复且语义一致时才提取共享代码。这个原则不固定业务模块数量，也不把其他历史候选目录视为实现承诺。下面的项目参考与候选方案保留其历史背景，当前实现以模块文档为准。

## 已实现的网页接入

- 首页以已接入功能为入口，当前业务功能只有信息调研；未启用采集时明确提示页面可预览，不能创建任务。`/research` 创建需求，`/research/:taskId` 查看进度和结果；账号页面负责注册、验证邮箱、登录、找回密码和退出，`/profile` 保存个人资料。导航在桌面为侧栏，窄屏为可关闭菜单。
- 浏览器请求 `/web-api/auth/*`、`/web-api/account/profile` 和 `/web-api/xhs/*`。网页应用根据 HttpOnly Cookie 对应的数据库会话取得已验证且启用的用户编号，直接注入共享小红书 APIRouter；不再用固定内部身份转发请求。列表、详情、取消和幂等记录都按用户隔离。浏览器不持有模型密钥、MCP Cookie 或服务端 API 令牌。
- 网页入口检查配置的 Host、Origin、跨站请求标记和自定义请求头，限制请求大小，对认证请求限流，私有响应使用 `no-store`。开发模式只允许本机访问；生产模式要求固定HTTPS来源和显式密钥；邀请注册需SMTP，当前closed内测允许disabled邮件，由服务器管理员CLI提供私有一次性密码设置链接。香港已运行Caddy与systemd，实际进度见[项目状态](project-state.md)。
- 构建后由同一 Python 进程服务 `frontend/dist`；只允许真实 SPA 页面和 assets，未知 API 或静态文件返回 404。开发时 Vite `127.0.0.1:5173` 将 `/web-api` 代理至 `127.0.0.1:18080`，Python 显式允许对应开发来源。内部脚本 `/api/xhs/*` 使用独立 CLI 入口，只服务原 `internal` 身份；旧任务不自动归给新注册用户。
- `capabilities` 报告采集开关与模型配置语法，不连接模型、MCP或worker；采集关闭时前端禁用新任务，后端返回503且不入队。它不等于外部服务实时健康检查。
- TanStack Query 管理服务端缓存与活动任务轮询；表单草稿留在当前标签页 sessionStorage，正式任务和结果保存在后端。退出、会话失效和切换账号时取消旧请求、清除私有缓存与草稿，避免显示上一用户数据。Markdown 答案不执行原始 HTML，不自动加载外部图片；出处可回到对应资料。
- 后端 Pydantic/路由生成 OpenAPI，前端脚本通过临时数据目录生成账号与小红书的 `api.generated.ts`，供请求封装实际使用。`npm run api:check` 比较生成结果，避免字段漂移；不恢复独立 contracts 草案或中间 JSON 副本。

网页端初版每个用户最多同时保留 2 个排队或运行任务，整站最多 20 个；限制在创建任务的数据库事务中检查。认证限流适用于单个网页进程，反向代理后基于连接来源的额度会由该代理的用户共享；扩成多网页进程前需要重新设计共享限流。可选invite模式使用共享邀请码，没有逐人邀请管理；当前线上为closed，使用管理员开通的团队账号。账号运行配置、开发邮件和上线准备见[账号与部署说明](accounts-and-deployment.md)。

新增功能时增加自己的前端模块、接口调用、路由、导航和首页入口；后端业务仍归所属模块。新增 SPA 页面也要同步网页服务允许的路径，保证直接刷新。页面数量、业务模块数量和 Agent 数量不必对应。

视觉实施按用户指定参考 [Anthropic frontend-design](https://github.com/anthropics/skills/blob/main/skills/frontend-design/SKILL.md)，交互与可访问性审查参考 [Vercel web-design-guidelines](https://github.com/vercel-labs/agent-skills/blob/main/skills/web-design-guidelines/SKILL.md)。类型、构建和后端行为检查之外，浏览器验收应覆盖键盘、窄屏、空结果、长内容、失败和取消；真实服务与内容质量另行验证。详情见 [前端 README](../frontend/README.md)。

## 实际项目参考

| 项目与性质 | 核实到的结构 | 对我们的借鉴 |
| --- | --- | --- |
| [Full Stack FastAPI Template](https://github.com/fastapi/full-stack-fastapi-template)，官方应用模板 | 同仓frontend/backend和根目录Compose。[后端](https://github.com/fastapi/full-stack-fastapi-template/tree/master/backend/app)有api、core、alembic及模型；[生成脚本](https://github.com/fastapi/full-stack-fastapi-template/blob/master/scripts/generate-client.sh)从后端导出OpenAPI，生成前端客户端。 | 适合参考初期全栈组织。其前端是React/Vite，并非Next.js；不能据此直接确定我们的前端框架。 |
| [Gemini Fullstack LangGraph Quickstart](https://github.com/google-gemini/gemini-fullstack-langgraph-quickstart)，Google官方演示 | 前后端分目录；[Agent代码](https://github.com/google-gemini/gemini-fullstack-langgraph-quickstart/tree/main/backend/src/agent)围绕graph、state、prompts、configuration等少量文件组织。 | 展示网页如何连接研究Agent。演示不等于完整的学生档案、访问隔离及产品运营系统。 |
| [Dify](https://github.com/langgenius/dify)，完整AI应用平台 | [Compose](https://github.com/langgenius/dify/blob/main/docker/docker-compose.yaml)中API和worker共用后端镜像、按不同模式运行；[contracts包](https://github.com/langgenius/dify/blob/main/packages/contracts/package.json)从后端OpenAPI生成TypeScript契约。 | 同仓代码可以独立运行；独立contracts有真实案例，但需要生成和检查链路。大平台其他子系统不适合全部照搬。 |
| [Onyx](https://github.com/onyx-dot-app/onyx)，完整搜索与AI应用 | [后端](https://github.com/onyx-dot-app/onyx/tree/main/backend/onyx)有server、background、connectors、db、deep_research、evals；[deployment](https://github.com/onyx-dot-app/onyx/tree/main/deployment)维护多种部署方式。 | 参考工具适配、数据、后台任务和评测职责，目录对应其实际已有功能。 |

补充：[Agent Chat UI的Stream实现](https://github.com/langchain-ai/agent-chat-ui/blob/main/src/providers/Stream.tsx)用SDK连接Agent服务并恢复线程。[Open Deep Research](https://github.com/langchain-ai/open_deep_research)展示精简的多Agent研究流程，但仓库已于2026-08-21归档，只作历史实现参考。

链接指向查阅时的项目分支，后续可能变化。首次实际采用时另锁版本、核查许可。本轮没有复制或运行这些项目。

## Infra放什么

Infra是infrastructure，负责软件怎样启动和部署，如Docker构建、Compose进程/网络、服务器环境、反向代理、备份和监控配置。真实数据库内容和密钥不存进这个代码目录。

FastAPI模板的[compose.yml](https://github.com/fastapi/full-stack-fastapi-template/blob/master/compose.yml)放根目录，Onyx则使用deployment。需要的是可重复启动与部署方式，目录名不是硬性标准。

我们的候选方案：初期有需要时用一个Compose文件和环境样例即可。独立infra/deploy目录在文件增多后再形成，不提前引入集群或多云层。数据库迁移归后端，随数据模型修改，可放backend/alembic或backend/migrations；参考[FastAPI的迁移目录](https://github.com/fastapi/full-stack-fastapi-template/tree/master/backend/app/alembic)和[Onyx的迁移目录](https://github.com/onyx-dot-app/onyx/tree/main/backend/alembic)。

## Evals放什么

Evals是evaluations，即AI效果评测。普通测试检查接口、权限、存储、取消和恢复；评测检查信息是否相关、证据是否支持结论、关键内容是否遗漏。它们可用同一测试框架，目录不必强行独立。

[Onyx的evals](https://github.com/onyx-dot-app/onyx/tree/main/backend/onyx/evals)在后端内，使用数据集和工具调用断言评估对话与检索。[Open Deep Research评测器](https://github.com/langchain-ai/open_deep_research/blob/main/tests/evaluators.py)放在tests中。

我们的候选方案：先做少量人工标注样本、评分规则与运行结果。例如小红书的学院和年份提取是否正确、指定名录中的相关导师是否遗漏、总结能否回到原文。开放式判断须人工抽查校准，不能只让模型给自己打分。现有三学科pilot.json只是未执行的采样计划，尚不是评测数据集或已实现评测平台。

## Contracts放什么

Contracts表示系统之间共同遵守的数据格式，如创建任务的参数、返回状态、事件和错误。关键是格式的唯一来源与同步机制。

有两条合理路线：

1. 后端模型为源，导出OpenAPI，再生成前端客户端。FastAPI的[官方指南](https://fastapi.tiangolo.com/advanced/generate-clients/)及模板[生成配置](https://github.com/fastapi/full-stack-fastapi-template/blob/master/frontend/openapi-ts.config.ts)展示此流程。
2. 多个服务或客户端需要稳定共享时建立独立契约包。Dify的packages/contracts是实例，其脚本仍从后端规格生成。

当前已采用后端 Pydantic 模型与路由 → OpenAPI → 前端 TypeScript 的生成链路。前端生成文件是实际消费者，类型检查同时覆盖页面调用；生成时不持久化中间 OpenAPI JSON。早期手写 JSON Schema 和 OpenAPI 草案已删除，独立导出仍可写入忽略目录。只有出现明确共享需要时再考虑单独的契约包。

## 后台目录怎样收敛

参考项目并不要求应用先有runtime/core/workflows/modules的整套层次。一个工作流包内的状态、提示词、工具与图组合，就可以表达第一条Agent任务。

| 职责 | 需要的代码 | 当前决定 |
| --- | --- | --- |
| API入口 | 请求、身份校验、状态读取 | 接口实现时形成 |
| 实际工作流 | 状态、执行步骤、模型指令与停止条件 | 围绕首条真实流程组织，业务边界待定 |
| 外部适配 | 小红书、网页、模型服务调用 | 用到哪个来源再增加哪个适配 |
| 数据访问 | 档案、任务、来源与结果的持久化 | 随实际模型建立 |
| 后台入口 | 长任务、取消和恢复 | 可与API共用后端包，以不同命令运行 |

core若保留，先限定为配置、认证等少量共享能力；不因为代码可能复用就放进去。自建runtime前先说明框架缺少什么。记忆是数据与读取策略，初期不要求独立服务。

## 早期候选结构（历史参考）

以下为实现前的候选，不是当前目录清单。当前前端及小红书组织以上文和实际 README 为准：

```text
frontend/                   网页
backend/
  app/                      API、首个工作流、工具与数据库代码按需形成
  tests/                    程序行为测试
  evals/                    有评测样本后建立，也可放tests中
docs/                       产品与架构决策
compose.yml                 采用容器运行时增加
```

前端目前已选择 React/Vite，后端继续使用 Python；没有引入 Next.js。未来遇到服务端渲染等实际需求时再重审。主仓库方向、运行进程与业务模块数量分别判断。

## 本轮修订

固定七模块登记已撤回，空登记和关联草案已清理；原候选仍保存在docs/proposals，只供回溯。旧骨架检查器已移除，验证以实际程序测试与有效文档引用为准。

当前小红书工具、流程、Skill和任务API已集中到同一模块，具体实现与验证范围以模块README为准。下一条功能按业务职责实现，真实复用出现后再提取公共代码；模块边界、记忆和部署方式继续按需求演进。

## 用户数据与文件补充

2026-10-03新增[用户数据与上传文件设计](data-and-files.md)，说明结构化数据、文件本体、解析预览、档案确认、Agent引用与删除的关系。该历史提案使用PostgreSQL和私有文件存储作为候选，具体服务商和表结构没有冻结。当前账号、个人资料和小红书任务实际使用单机持久SQLite；文件上传、解析预览与文档事实确认仍未实现，不能把账号上线准备视为完整材料管理能力。
