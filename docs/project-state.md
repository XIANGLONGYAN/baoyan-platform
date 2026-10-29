# 当前项目状态与下一步

更新：2026-10-29（Asia/Shanghai）。本页是持续维护的工作状态，接续时先读当前阶段，再核对实际代码和服务；产品方向见 [product-context](product-context.md)，协作规则见 [AGENTS](../AGENTS.md)。旧阶段的过程记录保留在 Git 历史，不把旧 PID、登录状态或测试日期当作当前事实。

## 上下文恢复检查点

截至 2026-10-29，先从以下结论恢复工作，不重做已完成的命名、域名购买或初始部署：

**本轮停点（最后验收中）**：网站已通过https://yanluai.cn公开运行，关闭注册、停用邮件，用户本人内测账号已创建，一次性密码设置说明在忽略的var/deployment/team-access-2026-10-29.md，已给用户文件链接；密码由用户自行设置，不知道也不应推测其密码。用户又确认小红书当前不可用，已明确告知并完成前后端采集开关：香港XHS_COLLECTION_ENABLED=0，页面提示未启用，API拒绝新任务且不入队。当前线上版本9ccdb75，GitHub自动发布首次成功（run40835993412，约102秒），本地264项后端检查及前端API一致性/类型/构建通过。待完成：云端合成账号/资料隔离及重启持久化、备份恢复、浏览器桌面/窄屏验收；清理合成数据，最终同步文档/PR说明。不要把云端小红书/模型说成可用。

代码已推送feat/frontend-workbench，PR2仍开放草稿，未替用户合并main。自动发布来自该分支（main待合并后生效），OIDC不创建长期AccessKey。已适配GitHub2026年7月后含owner/repo不可变ID的sub，保持精确仓库+分支限制；没有关闭不可变声明或放宽成通配。GitHub授权成功，token已含workflow，旧码均无须再输入。前两次CI失败为subject格式和Workbench目录已存在，均已修正，第三次CI完整成功。香港当前数据与原上海/本机独立，旧机未停机/退订。

云端验收的私有辅助脚本在var/deployment/cloud-smoke.py，状态在cloud-smoke-state.json。它使用两个明确标为合成的临时账号，不触碰真实用户密码。prepare已完成重置链接单次使用、登录、资料隔离等断言，末尾匿名请求漏加浏览器头导致返回403而非预期401（测试调用问题），已补头；另已恢复同一对合成账号的状态，正在跑login-existing。Mac代理为SOCKS，测试用`uv run --project backend --extra api --extra model --frozen --with socksio python var/deployment/cloud-smoke.py ...`，无需修改应用运行依赖。后续先核对现有结果再做一次服务重启、after-publish（实际验证重启后会话/资料及采集禁用），最后清理这两个合成用户/会话/私有链接；真实用户开通链接和账号必须保留。辅助脚本有prepare/login-existing/after-publish模式，不能重新prepare消耗已使用的链接。

**建议接续的第一项工作**：使用已验证的Workbench通道开始香港基础部署，先准备Python3.12与既有应用包，再落实仅已有账号登录、团队账号、HTTPS/域名、邮件及备份。Workbench路径`/Users/yanxianglong/.local/bin/workbench`，profile为yanluai-hk，地域cn-hongkong；底层复用`/opt/homebrew/bin/aliyun`的同名OAuth profile，无需用户另发密码/AccessKey或添加SSH公钥。连接/实例元数据在忽略的var/deployment/hong-kong.json，系统盘点在hong-kong-inventory-2026-10-29.json。旧connection.json仍属上海，不覆盖或误用。


- **目标与规则**：国内保研网页工作台，首批面向大三申请季；精简、模块化、复用成熟项目，不固定七模块或 Agent 框架。
- **品牌已定**：研路 AI；主标语“让你研路无碍”；小鹿陪伴向导。旧标语“靠谱的保研搭子”已被替换，品牌界面和小鹿尚未制作。
- **资源状态**：yanluai.cn已购买实名；旧上海ECS在同事个人账号下，曾完成SSH内测部署；用户本人新香港ECS试用已开通，10月29日经官方API和远程执行核实2核4GB、Ubuntu22.04.5、x86_64，运行中。
- **实际进度**：旧上海网页/API与worker的SSH内测在10月25日通过；新香港Workbench登录与系统盘点在10月29日通过，但尚未部署网页/worker/MCP。模型、真实SMTP、HTTPS、备份及新机完整调研未完成；网站未公开。
- **最新准入与发布需求**：首轮仅本人和同事使用，不开放公众注册；代码修改发布后在云端体验。当前代码只支持open/invite，严格关闭注册与自动发布尚未实现。本轮已连接香港新机，但未改动应用或公开配置。
- **当前未决事项**：新机可通过Workbench运维，直连SSH公钥尚未安装且不再是部署前置。试用额度/期限需在控制台另行复核；服务器开通不代表可无限免费使用。此前ICP申请状态未确认，不擅自撤销；旧机未授权退款/释放/过户。
- **代码位置**：当前分支 feat/frontend-workbench，PR #2 已核对为开放草稿、未合并 main。云端 release 是 072a0f9b69e4；本次确认其后本地应用源码/依赖没有变化，新增的是部署配置与项目记录。
- **连接复查**：本机 127.0.0.1:18080 的 SSH 转发在本次检查未能取得健康响应；不能据此推断云服务停了。需要时先重新核对连接与服务，再报告可用状态。私有连接元数据在 Git 忽略的 var/deployment/connection.json，包含目标/用户名和已知指纹，不含密码或私钥。
- **接续动作**：读 AGENTS → 本页 → product-context，再按任务看部署/模块文档与实际 Git。先对齐公开部署路线，不重新要求用户购买域名、办理商标或从零规划架构；任何未决选择不能当作用户批准。

## 当前阶段

**新香港ECS已于2026-10-29通过Workbench免密连接并完成只读盘点，应用与公开域名仍待部署。旧上海网页/API与worker保留2026-10-25的SSH内测记录。** `yanluai.cn`已购买实名。品牌表达为“研路 AI——让你研路无碍”，吉祥物为小鹿；现有界面仍是原“保研工作台”文案，小鹿与品牌界面尚未制作。

2026-10-25 已完成 SSH 登录、资源核对、依赖安装、后台服务启动，以及云端账号/资料冒烟与网页服务重启持久化验收。当前网站不是已完成公开上线的服务；采集与模型闭环、真实邮件、HTTPS、备案和数据备份仍待落实。

## 下一步

1. 用已验证Workbench profile定位香港实例并部署现有应用；新机系统Python3.10.12，需独立准备Python3.12。先核对现有源码/构建产物和私有运行目录，不能把上海连接、数据或系统Python假设套到香港。
2. 实现并验证关闭注册、团队账号和发布流程；配置域名/HTTPS、生产账号参数及所需邮件。应用尚未在香港运行；旧上海机未授权停机/退订。旧本机18080转发仅为历史内测入口，新旧数据集分开核对。
3. 在云机单独部署 MCP/浏览器，扫码登录小红书，先执行少量无模型关键词采集，再配置模型核验来源与总结。
4. 配置真实 SMTP；根据实际网站用途核对备案条件，完成域名解析、HTTPS、生产账号配置、备份与恢复验收后开放合作者访问。
5. 按实际反馈修正并整理当前 PR；新业务模块边界另行讨论，导师查找是已明确的痛点候选，不固定七模块。

当前商标或公司办理不是用户本轮任务。域名购买已完成，不把品牌保护事项当作重复购买域名的前置流程。

## 仓库与代码入口

- 私有仓库：https://github.com/XIANGLONGYAN/baoyan-platform 。本地：`/Users/yanxianglong/Desktop/保研agent/baoyan-platform`；上一级工作区本身不是 Git 仓库。
- 分支：`feat/frontend-workbench`；[PR #2](https://github.com/XIANGLONGYAN/baoyan-platform/pull/2) 目标 `main`。接续时查实时 Git/PR 状态，不能仅看默认 main。
- 应用实现基线为 `f2ef5a6`；云端当前 release 标识 `072a0f9b69e4`，应用代码没有新的业务行为改动。后续源记录以 Git 为准。
- 前端 `frontend/src/app/`、`modules/accounts/`、`modules/xiaohongshu/`；Python 网页入口 `backend/src/baoyan/web.py`，公共账号 `accounts/`，业务模块 `modules/xiaohongshu/`，共享路径 `baoyan/paths.py`。
- 实际配置：[前端启动](../frontend/README.md)、[账号/部署](accounts-and-deployment.md)、[账号实现](../backend/src/baoyan/accounts/README.md)、[小红书模块](../backend/src/baoyan/modules/xiaohongshu/README.md)、[连接器](../backend/src/baoyan/modules/xiaohongshu/connector/README.md)。

后端模型/路由生成 OpenAPI 与前端 TypeScript；更改接口用 `npm run api:generate`，再检查 `api:check/typecheck/build`。历史 proposals、旧 ADR 和 2026-10-03 架构汇报描述对应阶段，不代表当前完成状态。

## 云机已确认状态

| 项目 | 2026-10-25 实际核对 |
| --- | --- |
| 服务商/地域 | 阿里云 ECS，华东 2（上海） |
| 系统 | Ubuntu 24.04.5 LTS，x86_64，系统 Python 3.12.3 |
| CPU/内存 | 购买规格 2 vCPU/2 GiB；系统可见约 1.7 GiB，基础服务空闲时约 1.1 GiB 可用 |
| 磁盘/带宽 | 40 GiB 系统盘，约 35 GiB 可用；截图带宽为 3 Mbps |
| 网页 | `yanluai-web.service`，只监听 `127.0.0.1:18080` |
| worker | `yanluai-worker.service`，单消费者；MCP/模型未接通 |
| 服务权限 | 两项服务均以无交互登录、无 sudo 权限的系统用户 `yanluai` 运行，已启用开机启动和失败重启 |
| 公网入口 | 未部署 80/443 网站监听，未修改云安全组、DNS 或 SSH 密码 |

2026-10-25 用户提供并授权使用 SSH 登录；密码没有写入代码、文档或服务器应用配置。非秘密连接参数和已知指纹存放在本机 Git 忽略的 `var/deployment/connection.json`；密码与私钥不写入该记录，也不复制进版本化文档。

## 云端路径与依赖

- `/srv/yanluai/releases/072a0f9b69e4`：当前源码与本机构建的静态前端；`/srv/yanluai/current` 指向该 release。
- `/var/lib/yanluai/accounts/`、`xhs-app/`、`xhs-mcp/`：分别保存账号/资料/会话、任务/队列、未来连接器状态。尚未迁移本机历史数据或 Cookie。
- `/etc/yanluai/workbench.env`：root 私有配置。当前为 development、loopback origin、local 邮件箱；生产需要固定 HTTPS、SMTP、显式密钥和邀请配置。
- [scripts/systemd](../scripts/systemd/)：已实际安装使用的两项 systemd 配置，服务器 `systemd-analyze verify` 通过。没有安装 Node/npm、Docker 或公开反向代理。
- uv 0.11.2 的 Linux wheel 经官方 PyPI 元数据 SHA256 核对后安装。运行依赖从原 `backend/uv.lock` 导出，镜像安装用 `--require-hashes` 固定版本及内容；原锁文件未改动。Python 应用另装本地 pure-Python wheel。

本地忽略目录 `var/releases/` 包含预备包、运行依赖导出和应用 wheel，未包含真实 `.env`、数据库或登录状态。归档 SHA256 为 `c43b67202fc11aaf3eabd7ce34272b94d7c0386954968fb84459a02b25ea66fe`。这份源码归档与依赖补充文件已传到云机，不能再把“已生成预备包”当作全部部署进度。

## 验证记录

| 日期 | 验证范围与证据 |
| --- | --- |
| 2026-10-06 | 真实小红书底层登录、3 条搜索结果、1 篇正文；9 张图片只取得链接 |
| 2026-10-08 | 252 项后端测试；前端类型/构建；浏览器账号、资料、隔离、窄屏与合成调研验收 |
| 2026-10-24 | 本地 `npm run api:check`、`npm run build`（含 TypeScript）通过；未新增真实采集/模型请求 |
| 2026-10-25 | 真实云机两项服务运行；网页/健康/账号接口检查；注册 201、未验证登录拒绝、验证登录、资料 PATCH/GET、退出后 401、重启网页服务后资料仍在。合成账号与其验证邮件已清理；浏览器经 SSH 转发看到登录页 |

网页内部 Bearer `/api/xhs/*` 仍为 404，未登录的私有接口为 401。`/health` 仅证明 API 进程；worker 运行不代表小红书已登录。基础空闲 cgroup 内存约网页 84 MiB、worker 25 MiB，不含尚未部署的采集浏览器，不能由此承诺完整采集容量。

2026-10-25 部署期间未重跑 252 项全套测试，未发送真实模型/小红书/SMTP 请求。2026-10-26 仅整理恢复检查点并复核 Git/本机 API 连接，没有重新登录云机或修改运行配置。截图在本机忽略目录 `var/frontend-qa/cloud-staging-login-2026-10-25.jpg`。

## 域名与公开上线条件

用户已确认购买 `yanluai.cn`；同名、商标与此前域名候选记录见 product-context，不再作为域名购买任务。2026-10-25 Google 公共 DNS 查询已返回阿里云 NS，但 A 查询没有记录；没有替用户修改 DNS。域名实名已由用户确认完成，ICP备案未开始，拟按北京证件地址核对北京管局规则。

上海属于中国内地节点，公开网站的备案、HTTPS、SMTP 和实际用途要求见[部署说明](accounts-and-deployment.md)。在此之前保持 SSH 内测，不以改端口或直接 IP 访问替代备案。

## 数据与已知边界

本机 `.env`、`var/accounts`、`var/xhs-app`、`var/xhs-mcp` 被 Git 忽略；Git 同步不会迁移这些数据。云机与本机当前是独立数据集，不能重建用户后默认关联旧任务；SQLite WAL 备份应使用一致性备份方法。应用数据备份/恢复尚未实施，不从云备份进程存在推断已备份。

- 网页用户 UUID 隔离任务/资料；脚本内部 `internal` 历史不自动转给网站用户。网站账号与后台共享小红书采集账号是两套身份。
- 当前仅允许每用户 2 个、整站 20 个活动任务，认证限流是单进程实现，不是每日费用预算或计费系统。
- XHS 底层固定第三方 MCP v2.5.5，工具只有登录检查、搜索、正文读取；图片没有 OCR。临时 note_ref/token 不持久化，重新查询要重搜。
- MCP 目前要求 loopback HTTP；独立容器服务名不能直接套用。Linux 二进制清单为 AMD64，系统服务和浏览器依赖需分别验证。
- 邮件当前写云机私有 outbox，未发送真实邮箱；个人资料尚不自动注入模型。文档上传、导师推荐、面试、问卷、长期记忆、定时订阅、小鹿形象和成长地图尚未实现。

2026-10-25 备案准备补充：用户明确域名实名认证完成，ICP备案尚未启动。已核对阿里云个人/单位备案类型和网站信息填写说明；个人网站的内容与命名有约束，不能将实际保研 AI 产品虚报成个人博客。省份现已确认北京，接下来核对实际用途与主体资格，再指导本人在阿里云提交真实资料；证件、人脸和短信核验由用户在官方页面操作，不收集证件照片进仓库或聊天。此阶段没有提交备案订单、修改 DNS 或公开网站。
