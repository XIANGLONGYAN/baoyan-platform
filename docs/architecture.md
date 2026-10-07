# 仓库架构与参考依据

更新日期：2026-10-07。已确认网页作为产品入口，后端按业务模块组织；具体模块数量与边界继续由需求确定。当前已实现小红书模块，网页和其他业务模块尚未实现。此前七模块提案及早期参考保留其历史背景，不作为必须实现的清单。

本轮查看项目实际目录、源码和配置。下文把参考事实与我们自己的建议分开；任何项目的目录都不直接成为本产品的标准答案。

## 本轮确认的前后端边界

- `frontend/` 是确定要建设的网页：页面、交互、表单和任务进度。当前只有位置与职责说明，尚未选择并实现前端技术栈。
- `backend/src/baoyan/modules/` 保存业务能力。导师推荐、问卷等功能可以成为模块，不需要额外增加一层通用能力注册框架。模块边界按业务职责与数据责任确定，不按页面或Agent数量确定。
- 初期可以采用一个统一后端入口注册各模块API。同一进程内的模块协作用公开Python函数或服务接口；跨进程才通过HTTP等边界调用。目前仍是小红书模块自己的API入口，接入第二个实际模块时再提取统一装配入口。
- 模块只创建实际需要的文件：`connector/`、流程和`skills/`并非每个模块的强制模板。普通问卷的数据校验与保存可以完全用代码实现。
- 问卷若只是收集学生背景，是学生档案的一个输入方式；若包含题库、分支、版本、独立答卷和评分，则适合独立问卷模块。原始答卷与经过确认的学生档案分别保存，导师推荐读取所需档案，不直接操作问卷的数据表。
- 用户、登录、数据库连接等明确共用的基础能力按实际需求增加，保留一份实现；不提前搭建多层公共平台。

按用户本轮选择，已删除顶层 `tests/` 与 `infra/` 占位；顶层 `evals/` 的有效材料移到小红书模块内部。实际后端测试保留在 `backend/tests/`，`docs/` 文档保留。随后按用户确认，已清理 `contracts/` 草案、`apps/` 重复说明与旧骨架检查脚本；`scripts/` 仅保留MCP服务启动入口。

## 已采用的代码组织

用户已确认按功能模块集中组织代码。小红书实现位于 `backend/src/baoyan/modules/xiaohongshu/`：`connector/` 保存基础接入，`research/` 保存完整查询流程，`skills/` 保存研究方法，API、任务存储和后台入口在同一模块内。详见[模块 README](../backend/src/baoyan/modules/xiaohongshu/README.md)。

模块内部职责分开，代码位置集中；它们可以作为不同进程运行，不要求拆成独立仓库或微服务。跨模块使用公开服务入口；只有实际重复且语义一致时才提取共享代码。这个原则不固定业务模块数量，也不把其他历史候选目录视为实现承诺。下面的项目参考与候选方案保留其历史背景，当前实现以模块文档为准。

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

我们的候选方案：若用FastAPI，初版优先评估后端Pydantic模型到OpenAPI再到前端类型；有明确共享消费者时再独立成包。早期手写JSON Schema和OpenAPI草案已删除。当前以实际后端模型和路由为源，从 `/openapi.json` 读取或按需导出到忽略目录，避免多份字段同时维护。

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

## 待讨论的最小结构

这是基于案例的候选，不是已经冻结或迁移完成的布局：

```text
frontend/                   网页
backend/
  app/                      API、首个工作流、工具与数据库代码按需形成
  tests/                    程序行为测试
  evals/                    有评测样本后建立，也可放tests中
docs/                       产品与架构决策
compose.yml                 采用容器运行时增加
```

可以继续评估Next.js加Python，也可以评估模板的React/Vite。先依据交互和运行需要选择，不用项目目录替代产品决策。主仓库方向、运行进程与业务模块数量分别判断。

## 本轮修订

固定七模块登记已撤回，空登记和关联草案已清理；原候选仍保存在docs/proposals，只供回溯。旧骨架检查器已移除，验证以实际程序测试与有效文档引用为准。

当前小红书工具、流程、Skill和任务API已集中到同一模块，具体实现与验证范围以模块README为准。下一条功能按业务职责实现，真实复用出现后再提取公共代码；模块边界、记忆和部署方式继续按需求演进。

## 用户数据与文件补充

2026-10-03新增[用户数据与上传文件设计](data-and-files.md)，说明结构化数据、文件本体、解析预览、档案确认、Agent引用与删除的关系。候选方案使用PostgreSQL保存记录及归属、私有文件存储保存原件与派生文件；具体服务商和表结构仍待实现时确定。该补充不固定业务模块，也不表示数据库和上传服务已经实现。
