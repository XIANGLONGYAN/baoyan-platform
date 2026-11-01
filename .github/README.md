# GitHub 仓库配置

自动发布配置在 [workflows/deploy.yml](workflows/deploy.yml)。2026-11-01按用户确认将入口统一为main：功能PR触发检查，main变更检查成功后发布；手工workflow_dispatch也只允许main发布。工作流不自动合并PR。

流程分为verify和publish两个job：verify做后端测试、前端接口/类型检查与构建，并显式打包当前提交。main的构建包作为1天有效的GitHub artifact传给publish，不再重建另一份；publish经阿里云OIDC短期凭证和Workbench上传切换香港版本，再核对公开HTTPS提交编号。PR的verify没有id-token权限，publish会跳过。两项artifact Action固定官方提交SHA。实际首次发布与验收状态见[项目状态](../docs/project-state.md)，配置文件存在不代表云端已验收成功。

仓库变量：`YANLUAI_INSTANCE_ID`、`YANLUAI_OIDC_PROVIDER_ARN`、`YANLUAI_DEPLOY_ROLE_ARN`。由 `scripts/configure_ci.py` 使用运营者已有的阿里云/GitHub登录创建和核对；不创建长期AccessKey，不把本机OAuth凭证放进GitHub。云端执行权限绑定本项目实例，信任条件仍保留本仓库main和历史内测分支的精确限制，未改云端IAM；工作流发布条件已只允许本仓库main；只读实例查询按服务要求使用账户范围。

部署脚本为 `scripts/deploy.py`，运行数据固定在 `/var/lib/yanluai`，每次发布先做一致性SQLite备份，保留近10份同机备份及近3个代码版本（另保留当前回退版本）。新版本本机健康检查失败时切回原代码；不自动恢复或覆盖数据库。涉及数据库schema变更时另行设计迁移，代码回退不能代替数据迁移。

发布会重启网页和worker，正在执行的调研可能中断并被标记中断；当前不提供零停机保证。备份位于同机 `/var/backups/yanluai`，异地备份尚未配置。仅修改顶层README、AGENTS、docs或本说明不会触发发布；backend/frontend目录内README仍包含在当前路径过滤器中，会触发检查及发布。Actions界面可使用workflow_dispatch重新发布main，其他分支仅检查。PR与main的并发组分开，重复PR检查可取消，main发布不中途取消。

2026-10-29 首次完整自动发布验收通过：[run40835993412](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/40835993412)，约102秒，发布9ccdb75并通过公开HTTPS提交编号核验。GitHub新仓库的OIDC subject包含不可变owner/repo ID，配置脚本通过仓库API获取实际前缀，不沿用旧格式或关闭此保护。

2026-10-29 随后[run40839113594](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/40839113594)发布2382e50成功；发布前的登录会话和个人资料在发布后仍有效。小红书采集在香港显式关闭，不因worker运行或CI成功自动启用。

PR触发、job条件及并发配置参考[GitHub事件说明](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#pull_request)、[job条件](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-jobs-with-conditions)和[并发规则](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency)。实际合并与发布验收见项目状态，不把流程文件存在当作运行成功。

2026-11-01 main流程实际验收完成：[PR检查](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/41274484562)成功且publish跳过；[main检查与发布](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/41274608329)均成功，公开HTTPS返回整合提交2bad185。发布前后的账号记录摘要一致，实际服务与备份timer正常。PR #2已合并，旧已集成分支已备份清理。
