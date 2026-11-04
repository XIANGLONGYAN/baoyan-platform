# 当前项目状态与下一步

更新：2026-11-03（Asia/Shanghai）。本页记录当前事实；产品选择见[product-context](product-context.md)，协作规则见[AGENTS](../AGENTS.md)。历史阶段记录保留在Git历史中。

## 当前开发：小红书线上可用（2026-11-03）

**扫码已完成的新停点**：用户已明确回复“已扫码并确认登录，可以同步”。本机MCP启动PID58802，实际status=logged_in；已通过用户授权将本项目var/xhs-mcp/cookies.json私密同步到香港/var/lib/yanluai/xhs-mcp/cookies.json，校验摘要、权限600、owner yanluai，清理/etc/yanluai/staging临时文件，并重启采集器。正在运行云端status及“新闻传播 保研 面经”最多3条/读第一篇的验证（本机exec session1824）。不要再让用户重复扫码，先检查此结果。香港未登录访问会重定向rednote.com，导致国内站二维码选择器挂起，故采用本机扫码+同步；是否登录后能在香港访问国内来源仍待实际验证，不能据已复制Cookie宣称成功。

原生Codex安装器已遇到两处真实环境差异：服务器系统Python3.10无hashlib.file_digest，已改为既有流式digest支持sha512；官方0.166.0 Linux包的路径是vendor/x86_64-unknown-linux-musl/bin/codex，且含code-mode-host/bwrap等伴随资源。已改为安全解包完整官方bundle并保留布局，SHA512校验、ELF校验及版本检查，尚待重新上传运行。旧prepare-codex调用失败，没有成功安装或登录服务器Codex。CLI账号只能后续通过官方登录由用户授权，不复制桌面auth.json。

同时修复MCP关闭阶段ExceptionGroup遮蔽安全错误并暴露原始HTTP traceback的问题，保持显式取消传播；相关新增检查及模型/部署定向共79项通过。完整测试还需在最后改动后更新。当前仍无功能PR、无新应用发布、采集开关0；文档和代码在feat/xhs-online尚未提交。


**最新停点**：MCP与内置浏览器部署成功，服务active且/health正常；公网采集仍为0。二维码首次生成/下载/展示已超过4分钟，最新实际status仍not_logged_in，暂未执行真实搜索/正文。Cookie文件虽存在，也不能当成已登录。需要用户接手时重新生成新二维码，避免要求扫描过期图片。

Codex方向已完成本机可行性验证：原生CLI只读结构化probe成功，且新的CodexChatClient通过已有ChatGPT登录真实返回“连接成功，内测整理引擎可以正常响应”。未读取/复制auth.json、未索取API Key、未调用未经文档支持的私有接口。用户要求先复用Codex，已实现可选MODEL_PROVIDER=codex，保留原API路径；CLI自身shell、apps、plugins、MCP、web、agents等工具禁用，Python现有允许列表继续执行小红书工具；子进程只继承必要传输/认证位置变量，不传ACCOUNT_SECRET/模型key/MCP凭据。timeout/cancel会终止子进程组。生产网页只允许该模式配closed团队内测。

验证记录：本轮274项完整后端检查通过、83项模型/引擎定向检查通过；随后新增原生CLI安装器的安全解包检查，部署定向11项通过，全套预计276项（尚未据此宣称已全跑）。前端API/类型/构建检查正在执行。Codex官方npm主包0.166.0将linux-x64别名指向@openai/codex@0.166.0-linux-x64，不是独立存在的@openai/codex-linux-x64包；prepare-codex从官方registry取固定版本，校验sha512、仅解包ELF并验版本，不自动登录或改模型配置。正在上传新installer到/srv/yanluai/incoming/xhs-online/deploy.py，接下来在云机执行prepare-codex，再通过官方device-auth由用户完成独立服务器登录。尚未复制本机Codex授权到云端或在云端跑模型请求。

当前未提交变更含deploy.py、MCP unit、Codex适配/配置/引擎接入、生产closed限制、示例与测试、.env.example及状态；均在feat/xhs-online。还未创建该功能PR，main与线上应用代码仍2bad185（main另有纯文档提交）。后续先补组件README、跑必要剩余检查、创建并attach功能PR；新代码可以先以采集关闭状态发布，再完成登录和真实端到端验证后启用。用户已授权开发及线上可用，无需重复请求通用部署许可；具体账号登录由用户本人完成。


用户已明确今天重点开发小红书并线上可用，授权继续部署、验证与发布；导师发现/推荐由同事负责，不重复开发。规划讨论稿另在docs/product-roadmap-20261102与PR #3，本开发分支feat/xhs-online从main建立，不将未确认的整份规划混入实现。

当前检查：公开网站仍运行2bad185，网页/worker/Caddy正常；香港未安装MCP/浏览器、无Cookie和MCP令牌，采集关闭。项目本机.env和香港均未配置MODEL_API_BASE/MODEL_NAME/MODEL_API_KEY；已用异步问题请用户在本机.env填写，未要求发密钥到聊天，尚待回复。open_in_codex打开.env返回queued，不应假称用户已看到或填写。

已补scripts/deploy.py prepare-xhs与yanluai-xhs-mcp.service，复用当前锁定上游v2.5.5，实际GitHub tag commit和源码已核对。准备安装浏览器依赖、校验下载并以yanluai用户运行，绑定127.0.0.1:18060，私有AUTH_TOKEN与持久Cookie路径；部署脚本不会自动开采集开关。云端运维沿用Workbench profile yanluai-hk，地域cn-hongkong、实例i-j6ca134davjw5oyv3lt2；凭据不打印。辅助记录在忽略的var/deployment/xhs-online-inspection-2026-11-03.json。prepare脚本和unit已上传到/srv/yanluai/incoming/xhs-online；prepare-xhs于本轮成功，系统依赖和内置浏览器已安装，MCP服务已启用并健康监听127.0.0.1:18060，AUTH_TOKEN和Cookie路径已配置。小红书登录与搜索验收尚未完成。

当前等待：服务器二维码已生成并展示，远端/var/lib/yanluai/xhs-mcp/login-20261103.png，本机var/deployment/xhs-server-login-20261103.png，用户扫码结果问题待回复；二维码约4分钟有效，过期时按需重新生成。初始开发脚本仍在真实线上release 2bad185运行，因此无需提前部署新应用即可完成登录/采集验证。prepare命令独立执行，公网开关仍为0。针对凭据保留/冲突/符号链接的部署检查9项通过。

模型方向已变更：用户表示暂时没有模型API，询问能否复用其Codex。已查官方文档learn.chatgpt.com/docs/non-interactive-mode及auth、codex-sdk，官方支持私有可信自动化复用ChatGPT登录；本机Codex CLI0.164.0-alpha.11.1，login status显示Logged in using ChatGPT。已告知会研究Codex适配，不能把它当普通API地址；未读取/复制auth.json、未启动模型子进程、未在服务器配置Codex登录。不要继续要求用户先购买API。网页仍只有采集器部署完成，没有模型闭环或采集启用。当前将验证禁用额外工具的Codex纯文本/结构化响应适配，接口引擎继续可替换；如果方案不成立继续完成无模型采集。

下一步：优先检查扫码是否成功，少量搜索和正文验收；通过现有baoyan-xhs login生成服务器二维码，下载到本机私有路径展示给用户扫码，再验证实际status。少量搜索/正文先验收，配置模型后再验证网页智能调研。真实采集和模型都通过后再启用线上开关。用户扫码或模型配置若待定，继续完成独立代码/部署/测试，不报告完整可用。每个环节更新此停点。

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
