# 当前项目状态与下一步

更新：2026-11-03（Asia/Shanghai）。本页记录当前事实；产品选择见[product-context](product-context.md)，协作规则见[AGENTS](../AGENTS.md)。历史阶段记录保留在Git历史中。

## 两模块接入与发布（2026-11-03）

用户要求两个模块今晚均在网站可用，并授权沿用原DeepSeek配置。PR #4、#5已合并：原版18题与所有分支、材料提取、五项AI辅助、草稿/确认/历史/恢复，以及原版导师工作台、私有Node/LangGraph进程与Cookie身份网关均已入库。PR #6修复同版本运行复用和稳定请求指纹。线上f61ae2d发布与真实HTTPS合成验收已全部通过，Actions run41643338127：账号登录、问卷草稿/确认/幂等、DeepSeek真实学科推荐、导师真实报告、一位有据候选、同版本重开和两账号隔离成功，合成账号及记录已清理。此前d211b13的模型字段失败已由一次有预算上限的格式修正解决，未降低字段或引用校验。

PR #7同步模型修正、嵌入高度和六份汇报材料；PR #8补齐原版咨询与评价表单所需allow-forms。后者浏览器实际POST200，咨询回答841字、评价成功，图谱双端依据和比较可点击，390px无横向溢出、无脚本异常。最终应用版本b57cd96已合并并发布成功，Actions run41643996401完整通过，公开health与该提交一致；恢复时仍以Actions与health实际版本为准。

密钥仅在GitHub加密Secrets与服务器私有环境，实际旧DeepSeek密钥已检查不在任何Git跟踪文件。原注册与小红书开关保留。

已验证：后端297项、前端API一致性/类型/构建；导师网关3项含同版本复用、账号隔离和运行凭证不泄露；新增Node3项含字段修正上限和认证不重试。合成浏览器覆盖原问卷18题、v1/v2、草稿恢复、历史、PDF/DOCX、390px；导师实际页面成功呈现DeepSeek真实报告与一位有据候选，无脚本异常。五项问卷DeepSeek真实成功。原版分析首次结构失败补回形状示例；导师字段失败经受限修正后线上成功，两轮最终发布验收均通过。

规范画像与完整原答卷快照共存，schema1→2迁移；私有持久目录分别保存画像SQLite与导师FileStore/SQLite checkpoint。导师仅有南京大学两位真实样本，不代表全网覆盖或真实推荐质量已验收。Windows虚拟环境用于本机联调，完整后端检查在WSL/CI Linux执行，不混用依赖。

本机仓库D:\保研agent\baoyan-platform。验收辅助资料在忽略的var/profile-intake-qa，包含合成数据与截图；原独立项目位于C盘保研agent/baoyan-survey，不作为新的线上入口。调研报告、问题清单、交互汇报与协作教程在docs/reports，同步覆盖C盘汇报材料及原ZIP，不创建版本副本。

## 本轮仓库整理（2026-11-01）

已fetch并核对主仓库全部远端分支、全部PR及可见派生仓库。主仓库最新推送仍是10月29日c84bf80，没有看到同事新增提交；stephenguo30派生仓库只有初始框架。用户表示可能仍留在同事本机，这部分暂不等待，不因远端未见代码就认定同事未开发。

整理前main为b44e897，工作台分支c84bf80领先43个提交且无分叉，PR #2当时是可无冲突合并的开放草稿。最新Actions run40842264215成功，公开健康接口实际返回c84bf80。旧小红书分支已合并，本机三个账号分支的独有提交均有等价补丁进入工作台，不能误当作尚未集成的新工作。分支清单和协作方式见[CONTRIBUTING](../CONTRIBUTING.md)。

用户已明确确认“合并到main，统一发布入口”。[PR #2](https://github.com/XIANGLONGYAN/baoyan-platform/pull/2)已合并，主分支整合提交为2bad185b66f5eca23189fe820fee9444743254a7。本机已切换并同步main。两个远端旧分支和五个本机旧分支已清理；普通合并分支核对祖先关系，三个账号分支核对全部补丁等价，清理前已验证私有Git bundle备份。没有改写main历史、替同事提交或联系同事。

工作流已分verify/publish，功能PR只有检查权限，发布只允许本仓库main。[PR检查run41274484562](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/41274484562)成功、publish明确跳过；主分支[run41274608329](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/41274608329)的verify与publish均成功，264项后端检查和前端API一致性/类型/构建通过，实际构建包传递及云端发布通过。公开HTTPS和服务器current均为2bad185，发布前后账号记录摘要一致，仍保留1个真实账号；数据库完整性、网页/worker/Caddy/备份timer全部正常，closed/disabled/采集关闭配置保留。actionlint1.7.12及文档链接/差异检查通过。

GitHub默认分支和本机当前分支都是main，整理后远端与本机均只保留main。后续创建短期功能分支，经PR检查再合并main发布；同事代码以后从本机提交分支/PR接入，不需要重开仓库。最后的状态记录为顶层文档变更，不重新发布应用；健康接口revision表示最后部署的代码版本，可能与仅多了文档的Git HEAD不同。

## 上下文恢复检查点

**香港团队内测站已上线：[yanluai.cn](https://yanluai.cn)。** 登录、个人资料保存和按用户隔离可用；公开注册关闭，邮件停用，由服务器管理员开通账号并提供一次性密码设置链接。本人账号已创建且实际登录，密码由用户自行设置，AI不知道密码，不重新生成链接或要求用户重复授权。

**小红书搜索采集与智能调研暂不可用。** 模块代码、Skill、页面、API和worker存在，但香港未部署/登录MCP浏览器，模型API未配置；服务器显式设置 `XHS_COLLECTION_ENABLED=0`。首页与调研页均提示待启用，提交新任务返回503且不入队，历史读取保留。网页上线、worker运行、模型配置格式有效都不能证明真实调研闭环已通过。

GitHub自动发布已经实际成功：首次[run40835993412](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/40835993412)约102秒；随后[run40839113594](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/40839113594)发布2382e50成功。2026-11-01已通过[PR #2](https://github.com/XIANGLONGYAN/baoyan-platform/pull/2)整合到main，原feat/frontend-workbench已清理。后续从main建立功能分支，PR检查通过后合并main发布；实际发布结果以本页本轮记录为准。恢复时查询Git、Actions和 `/health` 的实际revision，不把文档中的版本当作永久当前值。

## 已完成与验证边界

- 后端264项检查通过；前端API生成一致性、TypeScript和生产构建通过。真实GitHub流水线执行相同检查并成功发布。
- 云端验证关闭注册、一次性设置链接及重放拒绝、Secure/HttpOnly/SameSite会话、匿名私有接口拒绝、内部脚本API不对网页暴露、两用户资料隔离。
- 真实保存资料后刷新仍在；手工服务重启及后续自动发布后，原会话和资料仍有效。
- SQLite使用一致性备份；已从同机备份复制到隔离临时目录，检查完整性和合成资料，不覆盖线上数据库。每日备份timer已运行，同机保留近10份；异地备份未配置。
- 浏览器验证桌面与360px窄屏、导航、个人资料保存，以及首页/调研页的采集禁用提示和禁用提交按钮。临时viewport已恢复，验收账号已退出。
- 两个明确标为合成的临时账号、其会话和5个临时设置链接已清理；本人账号及已登录会话保留，清理后又执行一致性备份。未发邮件，未执行云端真实小红书或模型请求。
- 截图与非公开验收辅助记录在忽略的 `var/frontend-qa/`、`var/deployment/`。不要将合成验收视为研究内容质量评测。

## 下一步

1. 在香港部署已锁定的MCP与浏览器，配置为后台服务，扫码登录运营者小红书账号，以实际登录检查为准。先少量验证不调用模型的关键词搜索、正文读取、来源与失败处理。
2. 配置服务端模型API地址、模型ID和密钥，执行小规模网页→任务→worker→MCP→模型→带出处回答的真实验收；通过后才启用采集开关。需要扫码时由用户本人操作，密钥不发聊天、不进Git。
3. 依据真实样本评估新闻传播、法学、社会学等信息质量；图片OCR、持续订阅、逐用户小红书绑定尚未实现。
4. 继续小范围内测，补异地备份和实际网络/资源监测；开放注册、SMTP、组织权限、付费及新模块另行按需求实现。本次用户已明确授权合并PR #2与收敛main发布，后续功能仍按PR流程。

2026-10-29用户确认小红书线上不可用，已说明缺少云端采集器/登录与模型连接；没有据此擅自启用功能或声称可用。

## 仓库与代码入口

- 协作基线为main，当前本机也在main；已合并的PR #2保留完整集成记录。
- 私有仓库：[XIANGLONGYAN/baoyan-platform](https://github.com/XIANGLONGYAN/baoyan-platform)。本地 `/Users/yanxianglong/Desktop/保研agent/baoyan-platform`，上一级不是Git仓库。
- 前端 `frontend/src/app/`、`modules/accounts/`、`modules/xiaohongshu/`；后端 `backend/src/baoyan/web.py`、`accounts/`、`modules/xiaohongshu/`。
- 模块按业务功能聚合connector、流程、Skill、API和存储，不固定七模块，不要求模块与Agent一一对应。普通表单可直接用代码，不预建大型Agent平台。
- 接口来自Pydantic与实际路由，生成前端类型；变更后运行 `npm run api:generate`、`api:check`、`typecheck`、`build`。
- 启动与边界见[前端说明](../frontend/README.md)、[账号/部署](accounts-and-deployment.md)、[账号模块](../backend/src/baoyan/accounts/README.md)、[小红书模块](../backend/src/baoyan/modules/xiaohongshu/README.md)、[连接器](../backend/src/baoyan/modules/xiaohongshu/connector/README.md)。

## 香港运行环境与运维

| 项目 | 2026-10-29已验证事实 |
| --- | --- |
| 资源 | 用户本人账号下的阿里云中国香港ECS试用，2核4GB，Ubuntu22.04.5 LTS、x86_64 |
| 运维 | 官方Workbench1.0.4，复用阿里云CLI3.3.14的OAuth profile `yanluai-hk`；地域 `cn-hongkong` |
| 运行环境 | 独立Python3.12、uv0.11.2；系统Python3.10不替换；前端由本机/CI构建 |
| 公开入口 | Caddy2.11.7提供80/443及有效HTTPS，转发127.0.0.1:18080；DNS已解析到香港 |
| 进程 | yanluai-web、yanluai-worker、caddy、yanluai-backup.timer均active；应用以无sudo的yanluai用户运行 |
| 代码 | /srv/yanluai/releases/完整提交SHA，current符号链接切换版本 |
| 数据 | /var/lib/yanluai/accounts、xhs-app、xhs-mcp；与代码发布分开 |
| 私有配置 | /etc/yanluai/workbench.env，root0600；生产HTTPS/显式密钥、closed/disabled、采集关闭 |
| 备份 | /var/backups/yanluai，同机SQLite一致性备份；北京时间每日04:15起、随机延迟最多5分钟 |

连接不需要用户另发密码或AccessKey，也不必再添加SSH公钥。Workbench路径 `/Users/yanxianglong/.local/bin/workbench`，阿里云CLI `/opt/homebrew/bin/aliyun`。两者显式选择同名profile，OAuth仅留在本机私有凭证文件，不输出、不上传到GitHub。

GitHub采用OIDC短期凭证，经Workbench上传发布。云端角色限制精确仓库/main/历史内测分支与本项目实例；GitHub发布job只允许本仓库main，PR无id-token权限；适配含owner/repo不可变ID的GitHub subject。已有workflow权限授权完成，旧设备码无需输入。发布前备份、失败切回原代码；不覆盖数据库，schema变化另做迁移。发布会重启服务，不能声称零停机。

## 私有记录与恢复注意

- `var/repository-backups/2026-11-01-before-main-merge.bundle`：清理前的Git可恢复备份，已verify；同目录JSON记录原引用，`var/deployment/repository-branch-cleanup-2026-11-01.json`记录清理清单。只备份Git版本，不包含忽略的用户数据与配置。
- `var/deployment/repository-integrity-before/after-2026-11-01.json`：本轮发布前后账号记录摘要与服务状态，私有保存，不打印真实资料或密码字段。`repository-final-check-2026-11-01.json`记录公开版本、PR合并和远端分支结果。

- `var/deployment/hong-kong.json`：当前香港连接/实例元数据；`hong-kong-inventory-2026-10-29.json`：首次盘点。
- `team-members.json`：真实开通账号元数据；`team-access-2026-10-29.md`：本人私有登录说明。首次链接已使用/到期，正常登录用用户自行设置的密码。
- `final-deployment-check-2026-10-29.json`：隔离/重启/采集拒绝及合成数据清理结果；`backup-restore-check-2026-10-29.json`：隔离恢复证据。
- `cloud-smoke.py`：此次私有验收辅助脚本，合成账号已删除，不直接重跑旧prepare/login-existing/after-publish。状态文件已去掉密码和Cookie，临时链接文件已清理。
- `connection.json`、早期release及18080 SSH转发属于同事上海旧机，不能用于香港部署。旧机未停机、未退订、未过户；旧机/本机数据和Cookie未自动迁移。

域名yanluai.cn已购买实名；香港路线已选且已部署，不重复要求购买服务器/域名、注册公司或商标。ICP备案未开始；此前内地备案讨论不作为当前香港部署前置，公安联网备案等后续适用手续仍待本人按实际用途落实。试用剩余额度与有效期需在控制台复核，不把3个月有效期当作连续免费时长。

品牌为“研路 AI”，标语“让你研路无碍”，网页文案已更新；小鹿形象、成长地图、技能树、导师推荐、模拟面试、问卷、文件上传、长期记忆尚未实现。2026-10-06本机真实小红书登录/搜索/正文是历史底层验证，不能冒充香港完整闭环。
