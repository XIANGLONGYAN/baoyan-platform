# 协作与分支说明

先读 [README](README.md) 和 [当前状态](docs/project-state.md)，再按任务阅读所属模块说明。代码集中在一个主仓库；个人电脑、派生仓库和主仓库中的分支不会自动同步。

## 本次仓库核对

2026-11-01 已从 GitHub 拉取并核对，以下是整理前的快照：

| 位置 | 核对结果 |
| --- | --- |
| `main`（b44e897） | 包含已合并的小红书模块，缺少后续网页、账号和发布实现 |
| `feat/frontend-workbench`（c84bf80） | 比main多43个提交，无分叉；是当时线上实际运行的代码版本 |
| [PR #2](https://github.com/XIANGLONGYAN/baoyan-platform/pull/2) | 完整工作台集成，整理时仍是草稿；GitHub确认可以无冲突合并 |
| `feat/xiaohongshu-connector` | 已经由[PR #1](https://github.com/XIANGLONGYAN/baoyan-platform/pull/1)合入main，没有独有提交 |
| 本机 `feat/accounts-backend/frontend/review` | 全部独有提交都有等价补丁进入工作台分支，无需重复合并；它们不是同事新推送的代码 |
| [stephenguo30的派生仓库](https://github.com/stephenguo30/baoyan-platform) | 只有main和最初框架提交799a7ab，未发现新增实现；不能据此断言同事本机没有代码 |

当时主仓库最新推送仍为10月29日；[最新发布检查](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/40842264215)通过，公开 `/health` 返回c84bf80。上述结果是有日期的记录，后续以实时Git与Actions为准。用户已表示同事可能尚未推送，本次整理不等待这部分。

整理结果：PR #2已合并到main，两个远端旧分支和五个本机旧分支在核对集成关系、验证Git bundle备份后清理。代码历史保留，后续统一从main建立功能分支；实际发布验收见project-state。

## 提交一个功能

一个功能使用一个短期分支和一个PR，代码、必要验证、模块说明放在同一次改动中。用户已确认将完整版本通过PR #2收进main，统一后续协作与发布入口；当前整合结果见该PR和project-state。

main保存已经集成的版本。后续从main建立功能分支，经PR检查后合并main，再自动发布；[工作流](.github/workflows/deploy.yml)将检查与发布分为不同job，PR没有云端发布凭证。可以手工重新发布main，其他分支不会发布。仅顶层说明文档变化不触发发布。

```bash
git switch main
git pull --ff-only origin main
git switch -c feat/你的功能名
```

这套工作流不等于已配置GitHub强制分支保护；目前采用团队协作约定。不要直接往main推送未经检查的功能。

同事已有本地代码时，先提交到自己的分支，推送主仓库或派生仓库，再提供PR。保留原提交以便核对；遇到分叉先比较差异，不用强制推送覆盖别人的历史。旧分支先确认合并或补丁等价关系再清理。

## 代码放哪里

- `frontend/src/app/`：工作台布局、路由和首页；`frontend/src/modules/<功能>/`：该功能页面、交互和接口调用。
- `backend/src/baoyan/modules/<功能>/`：所属业务的connector、流程、Skill、接口和存储；不是每个模块都必须有Agent或Skill。
- `backend/src/baoyan/accounts/`：公共账号能力；`baoyan.web`装配网页与用户接口。
- `scripts/`：实际运行、发布和备份；`docs/`：设计、决策和当前状态。历史候选目录不等于待开发清单，不预建占位层次。

接口以真实后端模型和路由为源，在前端生成类型，不分别维护手写接口草案。密钥、Cookie、数据库、真实学生资料和本机运行目录不进入Git。

## 按改动验证

后端行为改动在仓库根运行：

```bash
uv run --project backend --extra api --extra model --frozen pytest
```

前端或接口改动在frontend运行：

```bash
npm ci
npm run api:check
npm run typecheck
npm run build
```

接口变更先执行 `npm run api:generate` 并提交生成结果。页面改动还需在浏览器检查真实交互与窄屏，账号与数据访问改动需核对身份隔离。仅文档变动检查引用与差异，不把历史测试改写成今天重新执行。

代码能力、本机验证、云端启用、真实研究效果分别记录。2026-11-04小红书采集、DeepSeek总结与自主调研已通过小样本真实HTTPS验收；不能用模块存在、CI通过或网站在线替代实际验收，也不能据此声称大规模内容质量已经验证。实质性迭代同步模块README和project-state。
