# 协作与分支说明

先读 [README](README.md) 和 [当前状态](docs/project-state.md)，再按任务阅读所属模块说明。代码集中在一个主仓库；个人电脑、派生仓库和主仓库中的分支不会自动同步。

## 日常开发与合入

从 2026-12-12 起，仓库统一使用 **Pull Request + Rebase and merge**。每个功能或修复用独立分支提交 PR。`main` 要求通过 PR 合入，保持线性历史，禁止强推。合并前由负责人审查完整差异，等待本次触发的检查通过。

### 新任务

在干净的工作区从最新主线开分支。以下示例假设 `origin` 是主仓库，使用派生仓库时请从主仓库的 `upstream/main` 开分支，推到自己的 `origin`。

```bash
git fetch origin
git switch --no-track -c feat/example origin/main
# 完成开发，按下文验证并提交后
git push -u origin HEAD
```

在 GitHub 上向 `main` 提 PR。每个提交都会进入主线，提交说明应写清改动。GitHub 可以直接 rebase 且检查通过时，已有 PR 可以原地合入，无需重开或手动改写提交。

### 需要同步主线时

先确认处在自己的功能分支、工作区干净，并核对远端分支没有别人新增的提交。若 PR 目标是另一个分支，以下命令中的 `origin/main` 换成实际目标。

```bash
git status -sb
git fetch origin
git rebase origin/main
```

有冲突时逐个解决，用 `git add <已解决的文件>` 标记，再运行 `git rebase --continue`。需要回到操作前时用 `git rebase --abort`。完成后复查差异并重跑相关测试。

只在**你独占且已推送过的功能分支**被 rebase 改写时，执行 `git push --force-with-lease origin HEAD` 更新原 PR。若推送被拒绝，先核对远端的新提交。多人共用的分支先与协作者协调，避免覆盖别人提交。不要用 `git merge main` 同步功能分支。

### 合入与发布

在 GitHub 选择 **Rebase and merge**，命令行可使用 `gh pr merge <PR编号> --rebase`。按 [发布工作流](.github/workflows/deploy.yml) 的路径规则，业务改动合入后会再次检查并自动发布，纯文档改动一般不会触发部署。上线核对使用合入后 `main` 的新提交号，GitHub rebase 会生成新的 SHA。

合入后在本地更新主线，再开新分支继续下一项工作。

```bash
git switch main
git pull --ff-only origin main
```

## 多人并行与评审

预览入口、风险分流、当前版本核对和补验操作见[工程手册](docs/engineering.md)。

所有 PR 汇总给项目负责人。分支内先说明要验证的用户任务、受影响的共享接口和下游模块。修改同一数据结构、迁移或共用页面时协调顺序，保持每个 PR 可独立验证和回退。按 [PR 模板](.github/pull_request_template.md) 填写复现步骤和验证范围。

CI、AI 审核和人工结论均核对当前提交。新提交需重新核对，重跑同一提交以最新检查结果为准。分级自动合并与独立测试站为[治理计划](docs/roadmap.md)。规则实际启用前继续由负责人审查和合入。包含学生资料、账号、模型读取范围、迁移或部署的变更需明确说明风险。

发布时依次记录主线 SHA、实际在服 SHA、各项业务验收和跳过原因。若版本已经切换而验收中断，先查失败阶段和补验范围，不能直接把这次发布判定为全部成功或直接重装。

## 代码放哪里

- `frontend/src/app/`：工作台布局、路由和首页；`frontend/src/modules/<功能>/`：该功能页面、交互和接口调用。
- `backend/src/baoyan/modules/<功能>/`：所属业务的connector、流程、Skill、接口和存储；不是每个模块都必须有Agent或Skill。
- `backend/src/baoyan/accounts/`：公共账号能力；`baoyan.web`装配网页与用户接口。
- `scripts/`：实际运行、发布和备份；`docs/`：设计、决策和当前状态。历史候选目录不等于待开发清单，不预建占位层次。

接口以真实后端模型和路由为源，在前端生成类型，不分别维护手写接口草案。密钥、Cookie、数据库、真实学生资料和本机运行目录不进入Git。

## 按改动验证

后端行为改动在仓库根运行：

```bash
uv run --project backend --extra api --extra model --extra message-sources --extra mentor-import --frozen pytest -q
```

前端或接口改动在frontend运行：

```bash
npm ci
npm run api:check
npm run typecheck
npm run test:unit
npm run build
```

接口变更先执行 `npm run api:generate` 并提交生成结果。页面改动还需在浏览器检查真实交互与窄屏，账号与数据访问改动需核对身份隔离。仅文档变动检查引用与差异，不把历史测试改写成今天重新执行。

代码能力、本机验证、云端启用、真实研究效果分别记录。2026-11-04小红书采集、DeepSeek总结与自主调研已通过小样本真实HTTPS验收；不能用模块存在、CI通过或网站在线替代实际验收，也不能据此声称大规模内容质量已经验证。实质性迭代同步模块README和project-state。
