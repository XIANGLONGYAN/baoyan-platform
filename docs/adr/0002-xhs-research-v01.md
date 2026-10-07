# 小红书查询 v0.1：业务 API、Skill 与持久任务

日期：2026-10-06。状态：本轮采用并实现代码；真实模型与新 API 的完整闭环待联合验收。

## 问题与范围

已有连接器能通过第三方 MCP 服务搜索和读取小红书，但还不能直接成为网页或保研工作流可复用的任务接口。用户确认先开发模块代码与 Skill 初版，保存资料和结果，并写明后续迭代。

本轮限定为单操作者、共用一份小红书账号的内部验证。明确关键词采集和自然语言调研共用查询流程；完整前端、定时订阅、OCR、多用户以及其他保研模块后移。不固定整个仓库的业务模块数量。

## 采用的实现

1. **FastAPI + Pydantic**：路由接收任务，提供列表、状态、结果和取消；Pydantic 与实际路由作为接口唯一来源，生成 `var/generated/xhs-openapi.json`。早期手写草案已清理，生成文件按需导出，不提交副本。
2. **Huey `SqliteHuey` + 独立 worker**：复用现成的持久队列和消费者；API 和 worker 共用后端 Python 包，独立运行。worker 默认一个消费线程，文件锁限制同一数据目录只启动一个实例。
3. **SQLite 任务快照**：另存请求、owner、状态、来源、结果、时间与取消标记。短写事务保证幂等提交、原子认领和取消竞争。Huey 自身结果存储关闭，业务可见结果以任务库为准。
4. **固定的包内 Skill**：`xhs-research/SKILL.md` 指导关键词、筛选、年份与出处；实际调用时读取并注入模型，记录内容 SHA256。不实现动态 Skill 商店或远程下载。
5. **复用已有 MCP 与模型桥接**：继续运行锁定的上游 MCP 服务；共用查询流程只开放允许的读取工具，并由代码强制预算、实际来源记录和引用存在校验。

实际代码集中在 `backend/src/baoyan/modules/xiaohongshu`。API与worker说明集中在模块README，重复的 `apps/` 说明目录已清理。

## 为什么当前这样选

Huey 官方提供 SQLite 后端及独立 consumer，可以复用队列机制而不另装 Redis。本机单账号、串行查询阶段采用它的运行依赖较少；这属于本产品阶段性的取舍，不表示 Celery/Redis 不适合更大部署。[Huey 指南](https://huey.readthedocs.io/en/latest/guide.html)、[SqliteHuey API](https://huey.readthedocs.io/en/latest/api.html#SqliteHuey)

任务库需要可查询的业务状态和来源快照，因此单独保存，而不把队列内部返回值当成产品数据。SQLite 适合本轮本机验证；此前 PostgreSQL 与私有对象存储仍是多用户平台的数据候选，没有在这次小功能里一并实现。

FastAPI 可由实际模型生成 OpenAPI，再供客户端生成工具使用。本轮先导出定义并提供无额外 SDK 负担的 HTTP 示例，前端客户端生成留待网页确定后接入。[FastAPI SDK 生成说明](https://fastapi.tiangolo.com/advanced/generate-clients/)

Skill 是可信的方法文本，实际工具执行仍由程序控制。当前是单次有界工具调用流程，没有检查点图、人工审批节点或多 Agent 协同需求，因此尚未接入 LangGraph。将来需要分步骤持久恢复时，再比较其已有机制；不会自行扩展成通用图调度器。应用加载技能内容的方式参考 [Agent Skills 接入指南](https://agentskills.io/client-implementation/adding-skills-support)。

## 明确的限制与恢复语义

- 所有 API 令牌持有者共用 `internal` 身份和任务历史。虽然存储接口检查 owner，本轮没有多用户身份发行或独立小红书账号绑定。
- 默认业务 API 仅绑定本机回环地址。API、MCP、Cookie 和模型使用各自凭据；模型与业务响应不获得账号凭据。
- 小红书访问依赖浏览器和临时搜索引用。一个任务在同一连接内完成搜索与读取，不持久保存 `note_ref` 或访问 token。
- worker 重启把旧 `running` 标记 `interrupted`，已请求取消的标记 `cancelled`；已得来源保留，外部调用不自动重放。仍为 `queued` 的记录重新入队，重复消息由原子认领消化。
- 本轮没有逐步恢复、外部调用恰好一次保证、多机租约、账号池或自动采集重试。
- 模型答案校验能确认引用来自本次已读正文，不能自动证明语义正确。OCR、评论采集、招生事实核验和质量评测尚需后续迭代。

## 验收与演进

离线测试覆盖任务存储、队列/API、权限、预算、引用、取消与恢复。2026-10-06 既有底层实测已验证搜索和正文读取；新业务 API + Skill + 真实模型尚需单独验收，不能用离线替身结果代替。

后续按信息质量、持续关注、网页、多用户和运行可靠性推进，具体范围见[迭代路线](../roadmap.md)。出现真实需求后再评估 PostgreSQL、分布式队列或 LangGraph，不从现有目录推导必须实现的架构。
