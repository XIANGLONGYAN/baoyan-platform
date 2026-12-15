# 研路 AI 当前架构

按 2026-12-15 的主线 `664b40d439` 核对。线上验证见[当前状态](project-state.md)，功能目标见[路线图](roadmap.md)，早期方案见[选型记录](architecture-notes-2026-10.md)。

## 运行方式

|入口|职责|从哪里读代码|
|---|---|---|
|网页|React、TypeScript 和 Vite。首页展示虚构案例，登录后工作台汇总个人事项，五个业务模块处理具体任务。|[页面路由](../frontend/src/app/App.tsx) · [导航](../frontend/src/app/navigation.ts) · [请求封装](../frontend/src/shared/http.ts)|
|Web 服务|FastAPI 装配账号、业务路由、存储和前端静态页面。开发模式下 Vite 代理 API，生产环境由同一应用提供网页。|[Web 入口](../backend/src/baoyan/web.py) · [账号](../backend/src/baoyan/accounts/README.md) · [模块索引](../backend/src/baoyan/modules/README.md)|
|后台任务|Huey 与 SQLite 保存队列和业务状态。现有命令 `baoyan-xhs-worker` 也处理导师、面试、公告、材料、阅读及周期任务。调整前核对队列标识、任务恢复和重复执行。|[任务注册](../backend/src/baoyan/jobs.py) · [启动与恢复](../backend/src/baoyan/modules/xiaohongshu/worker.py)|
|外部能力|各模块按需要调用模型、检索和文档转换。部分能力需要独立配置、运行进程或数据版本。|[前端联调](../frontend/README.md) · [部署说明](accounts-and-deployment.md)|

启动命令见[根目录说明](../README.md)。新页面需要验证导航点击、地址直达和刷新。改服务接口后，由[生成脚本](../frontend/scripts/generate-api.mjs)从 FastAPI 路由生成前端类型，执行 `api:check`，避免另建手写字段表。

## 已有跨模块路径

- **画像到材料、导师、面试**　问卷和手动编辑在确认后创建版本。[画像存储](../backend/src/baoyan/modules/profile_intake/store.py)记录版本，[事实生成](../backend/src/baoyan/modules/profile_intake/context.py)供[材料](../backend/src/baoyan/modules/materials/service.py)、[导师](../backend/src/baoyan/modules/mentor_matching/discovery_engine.py)、[面试](../backend/src/baoyan/modules/interview/service.py)按需使用。修改时检查历史版本、附件与下游读到的内容。
- **申请到面试**　[申请记录](../backend/src/baoyan/modules/applications/schemas.py)可以关联画像和材料版本。检查指定申请的简历选择、旧版本失效、面试复盘及重答，参考[浏览器用例](../frontend/tests/application_practice_browser.py)。
- **导师发现到意向与联系**　匹配比较使用 [mentor-discovery](../frontend/src/modules/mentor-discovery/api.ts)。旧页面路径已重定向，旧服务接口仍在 [mentor_matching/api.py](../backend/src/baoyan/modules/mentor_matching/api.py)。兼容接口的验证结论与用户入口分开记录。
- **申请到工作台**　[消息中心](../frontend/src/app/workspace/inbox.ts)汇总申请截止、材料清单和待办。资讯订阅保留在信息搜集的消息速递中。

每次跨模块读取都核对当前账号、资源归属、来源和版本。新模块优先复用已有记录，保留学生确认的事实、推断、官网来源及经验信息的区别。工作流可按任务调用模型。当前没有跨模块常驻自主 Agent。

## 从变更到发布

按[协作指南](../CONTRIBUTING.md)提交 PR。符合[工作流路径条件](../.github/workflows/deploy.yml)的主线推送会构建、验证并发布。安装使用[部署脚本](../scripts/deploy.py)。`/health` 只报告 API 进程与提交号。判断学生能否完成任务，还要核对后台任务、实际页面和业务验收结果。独立测试站、每个 PR 的预览与分级自动合并属于[治理计划](roadmap.md)，不能仅凭这份文档认定已经启用。
