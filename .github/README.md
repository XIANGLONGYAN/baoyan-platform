# GitHub 仓库配置

自动发布配置在 [workflows/deploy.yml](workflows/deploy.yml)，当前内测跟随 `feat/frontend-workbench` 的前后端、脚本变更；合并到 `main` 后也会跟随main。PR合并另行处理，工作流不会自动合并分支。

流程：后端测试 → 前端接口/类型检查及构建 → 显式打包当前Git提交 → 阿里云OIDC短期凭证 → Workbench上传并切换香港版本 → 核对公开HTTPS健康接口的提交编号。实际首次发布与验收状态见[项目状态](../docs/project-state.md)，配置文件存在不代表云端已验收成功。

仓库变量：`YANLUAI_INSTANCE_ID`、`YANLUAI_OIDC_PROVIDER_ARN`、`YANLUAI_DEPLOY_ROLE_ARN`。由 `scripts/configure_ci.py` 使用运营者已有的阿里云/GitHub登录创建和核对；不创建长期AccessKey，不把本机OAuth凭证放进GitHub。云端执行权限绑定本项目实例，信任条件限制本仓库的上述分支；只读实例查询按服务要求使用账户范围。

部署脚本为 `scripts/deploy.py`，运行数据固定在 `/var/lib/yanluai`，每次发布先做一致性SQLite备份，保留近10份同机备份及近3个代码版本（另保留当前回退版本）。新版本本机健康检查失败时切回原代码；不自动恢复或覆盖数据库。涉及数据库schema变更时另行设计迁移，代码回退不能代替数据迁移。

发布会重启网页和worker，正在执行的调研可能中断并被标记中断；当前不提供零停机保证。备份位于同机 `/var/backups/yanluai`，异地备份尚未配置。仅修改顶层README、AGENTS、docs或本说明不会触发发布；backend/frontend目录内README仍包含在当前路径过滤器中，会触发检查及发布。合并默认分支后可在Actions界面使用 `workflow_dispatch`；目前以推送内测分支触发。

2026-10-29 首次完整自动发布验收通过：[run40835993412](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/40835993412)，约102秒，发布9ccdb75并通过公开HTTPS提交编号核验。GitHub新仓库的OIDC subject包含不可变owner/repo ID，配置脚本通过仓库API获取实际前缀，不沿用旧格式或关闭此保护。

2026-10-29 随后[run40839113594](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/40839113594)发布2382e50成功；发布前的登录会话和个人资料在发布后仍有效。小红书采集在香港显式关闭，不因worker运行或CI成功自动启用。
