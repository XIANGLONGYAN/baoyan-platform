# 保研网页工作台

更新日期：2026-10-03。目标是国内推免学生的网页工作台和持续任务系统。

GitHub：[XIANGLONGYAN/baoyan-platform](https://github.com/XIANGLONGYAN/baoyan-platform)，私有主仓库，主分支为main。

**当前处于架构研究和首个连接器实现阶段。**业务模块数量与边界尚未确定，之前七模块和多层后台结构保留为候选。已实现通用的小红书MCP接入与API模型调用示例；完整网页、业务API与保研工作流仍待开发。

## 已实现的接入

- [小红书MCP连接器](backend/src/baoyan/connectors/xiaohongshu/README.md)：复用锁定的上游服务与官方MCP SDK，开放登录检查、搜索和笔记读取。
- [API模型调用示例](backend/examples/xhs_api_model.py)：模型和API地址由环境配置，不绑定保研任务。
- 本地已验证真实MCP连接及未登录状态；真实笔记读取和模型端到端调用需先完成扫码登录与模型配置。

## 当前文档

- [架构设计完整汇报](docs/architecture-report-2026-10-03.md)：产品、系统、数据、Agent和实施状态汇总。
- [参考项目与架构修订](docs/architecture.md)：源码依据，解释infra、evals、contracts和后台职责。
- [用户数据与上传文件](docs/data-and-files.md)：账号、档案、文件、解析、权限、版本和记忆的关系。
- [接口方案待选项](docs/contracts.md)
- [下一步验证顺序](docs/roadmap.md)
- [主仓库决策记录](docs/adr/0001-monorepo.md)
- [空的模块登记表](contracts/modules.json)
- [开发规则](AGENTS.md)

## 现有文件

apps、backend、infra等目录保留前次占位说明，具体位置未定案。contracts中的Schema和API是讨论样例；evals/xhs_research/pilot.json是未执行的采样配置。历史候选保存在docs/proposals。

主仓库方向、进程部署方式、接口来源和业务模块划分分别判断。先参考真实项目完成一条实际任务，再决定提取哪些公共结构。

## 离线检查

```bash
python3 scripts/check_scaffold.py
```

检查只核对文件、引用、草案一致性和部分约束，不要求固定模块数量，也不替代完整Schema校验、应用测试和效果评测。

连接器的独立测试：`uv run --project backend --extra model --frozen pytest`。

已准备[GitHub Actions模板](docs/automation/check-scaffold.workflow.yml)。当前登录授权缺少workflow权限，远程自动检查尚未启用；可以先在本地运行上述命令。
