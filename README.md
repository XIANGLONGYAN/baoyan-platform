# 保研网页工作台

更新日期：2026-10-06。目标是国内推免学生的网页工作台和持续任务系统。

GitHub：[XIANGLONGYAN/baoyan-platform](https://github.com/XIANGLONGYAN/baoyan-platform)，私有主仓库，主分支为 main。

**当前已实现小红书连接器，以及首个查询模块的业务 API、Skill 和后台任务代码。** 这一版用于单操作者内部验证；网页是已确定的产品入口，代码位置为[frontend](frontend/README.md)，当前仍未实现页面；多用户、持续订阅和其他保研流程也尚未实现。业务模块数量与边界继续开放，不沿用历史七模块提案作为开发清单。

## 从小红书模块开始

- [查询模块 README](backend/src/baoyan/modules/xiaohongshu/README.md)：安装、三个服务进程、API 请求、Skill、任务保存、预算、限制和后续迭代。
- [查询 Skill](backend/src/baoyan/modules/xiaohongshu/skills/xhs-research/SKILL.md)：保研资料查询、筛选、出处和信息缺口的方法。
- [HTTP API 调用示例](backend/examples/xhs_task_api.py)：提交明确关键词或自然语言任务，轮询结果。
- [底层 MCP 连接器](backend/src/baoyan/modules/xiaohongshu/connector/README.md)：复用锁定的上游浏览器服务和官方 MCP SDK，可独立使用。
- [通用模型调用示例](backend/examples/xhs_api_model.py)：直接连接模型与工具，适合验证底层 function calling。

查询模块采用 FastAPI、Huey `SqliteHuey` 队列与 SQLite 任务库。模型用于研究方法和总结，实际工具允许列表、预算、取消、鉴权和来源记录由代码保证。单个小红书账号串行执行任务；默认监听本机业务 API `18080`，MCP `18060`。

从仓库根目录安装及离线验证：

```bash
uv sync --project backend --extra api --extra model --frozen
uv run --project backend --extra api --extra model --frozen pytest
python3 scripts/check_scaffold.py
```

实际运行还需启动 MCP、API 和 worker，并由操作者完成小红书登录，详见模块 README。`collect` 采集模式可以不配置模型；自然语言 `research` 或采集后总结需要服务端模型配置。密钥、Cookie、任务数据库和真实采集资料均放在 Git 忽略的私有路径中。

## 已验证与尚待验收

2026-10-06 已有底层连接器实测完成登录、关键词搜索及一篇正文读取；图片只取得链接。本轮新增 API、Skill 与任务系统按离线测试验证，不把替身模型输出当作真实研究结果。**真实模型尚未配置，新模块完整闭环将与操作者另行验收。**

离线测试和骨架检查不替代小红书站点兼容性、模型服务兼容性或内容质量评测。当前没有对外上线服务。

## 架构与设计文档

- [小红书 v0.1 决策记录](docs/adr/0002-xhs-research-v01.md)：框架选择、职责、单账号边界与恢复取舍。
- [实际接口与历史草案的关系](docs/contracts.md)
- [迭代路线和验收顺序](docs/roadmap.md)
- [参考项目与架构修订](docs/architecture.md)：早期源码调研与候选方案。
- [用户数据与上传文件](docs/data-and-files.md)：长期账号、档案、文件和记忆设计，尚未完整实现。
- [2026-10-03 架构汇报](docs/architecture-report-2026-10-03.md)：早期阶段快照，最新实现以代码和本 README 为准。
- [主仓库决策](docs/adr/0001-monorepo.md)
- [开发规则](AGENTS.md)

`contracts/generated/xhs-openapi.json` 从实际 FastAPI 路由与 Pydantic 模型生成；其他已有手写接口与 Schema 保留草案身份。`contracts/modules.json` 的空登记不代表当前没有实现小红书查询包，也不是固定模块清单。`backend/src/baoyan/modules/xiaohongshu/evals/pilot.json` 仍为未执行的三学科采样计划，真实数据不存入仓库。

顶层 `tests/`、`infra/` 和 `evals/` 占位已清理，实际测试保留在 `backend/tests/`，小红书评测材料归模块内部；API 与 worker 的实际入口在 `backend/src/baoyan/modules/xiaohongshu`。仅在出现明确复用需求时提取公共层。

已准备 [GitHub Actions 模板](docs/automation/check-scaffold.workflow.yml)。此前 GitHub 授权缺少 workflow 权限，尚未启用远程自动检查；验证先在本地执行。
