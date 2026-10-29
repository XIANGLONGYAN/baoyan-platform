# 账号、个人资料与上线准备

2026-10-29 部署迭代中：新增严格关闭注册及管理员CLI账号开通；关闭注册时可以显式停用邮件，初次密码设置通过私有一次性链接完成，详见[账号说明](../backend/src/baoyan/accounts/README.md)。香港已完成Python3.12/Caddy基础环境，发布脚本、同机SQLite备份及GitHub OIDC工作流正在接通，实际上线与验收以[项目状态](project-state.md)为准。以下早期邀请注册/SMTP路径仍可选，不代表关闭注册内测必须先购买邮件服务。

本轮先完成可以在本机验证的账号和个人资料基础。域名和云服务器不是开发的前置条件；仓库中的实现也不代表网站已经部署到公网。

## 代码与数据各放哪里

前端负责注册、登录和个人资料页面；后端的公共账号能力负责验证身份、保存资料，业务模块使用这份身份检查自己的数据归属。小红书模块仍保留工具接入、任务执行和结果存储，不自行维护第二套网站账号。

GitHub 保存程序代码、数据模型和配置样例。真正的账号数据库、用户资料、会话、邮件测试文件、小红书登录状态和密钥保存在被 Git 忽略的运行目录。数据库文件不能放进网页静态资源目录，也不能提交进仓库。

网站账号和小红书账号分别管理。用户登录工作台后，任务关联其网站用户编号；后台仍使用运营者配置的小红书采集账号执行任务。注册网站账号不会自动创建或登录小红书账号。

旧版本的小红书任务属于固定的 `internal` 身份。本轮不自动把这些历史记录转给任何新注册用户；新用户从自己的任务记录开始。原来的内部 API 仍供本机脚本使用，不作为公开网站的登录入口。

## 复用与边界

基础认证复用 [FastAPI Users](https://github.com/fastapi-users/fastapi-users) 的注册、密码校验、邮箱验证和找回密码能力，以数据库保存浏览器会话。页面脚本不能读取 HttpOnly 会话 Cookie，后端从已验证的会话得到当前用户编号，不接受页面指定的数据归属。

该库目前处于维护模式，继续提供安全和依赖维护，不新增功能。我们将集成集中在账号代码内，业务模块依赖“当前用户”，不直接依赖库内部实现，便于后续替换。具体依赖版本以 `backend/uv.lock` 为准。

个人资料包括显示名称、本科学校、专业、预计毕业年份、目标方向和个人简介，内容由用户填写并保存。邮箱用于账号身份，本轮不通过资料编辑接口更改邮箱、密码或权限字段。

本轮不包含简历/PPT 上传、文件解析、模型长期记忆、组织协作、付费订阅或后台管理界面。后续上传功能需要另加文件存储与逐文件权限检查，不能只复用一个下载链接。

## 本机启动与验收

在仓库根目录使用现有 `.env`，按 [配置样例](../.env.example) 增加账号配置；不要覆盖已有的模型和小红书配置。以下默认值可以先在本机运行：

```dotenv
ACCOUNT_ENVIRONMENT=development
ACCOUNT_PUBLIC_ORIGIN=http://127.0.0.1:18080
ACCOUNT_REGISTRATION_MODE=open
ACCOUNT_MAIL_BACKEND=local
```

账号数据默认在 `var/accounts/`，其中 `accounts.sqlite3` 保存账号、资料和会话，`outbox/` 保存开发邮件。`ACCOUNT_DATA_DIR` 可以指定其他私有绝对路径。任务数据继续使用 `XHS_APP_DATA_DIR`，两份数据需要一起保留；删掉账号库会使用户失去原有身份与任务关联。

先构建前端，再启动网页服务：

```bash
cd frontend
npm ci
npm run build
cd ..
uv run --project backend --extra api --extra model --frozen --env-file .env baoyan-web serve
```

打开 <http://127.0.0.1:18080/>，注册一个测试账号，按开发邮件链接完成验证后登录。在个人资料页填写并保存，再刷新确认数据仍在。退出后注册第二个账号，验证两者的个人资料和任务记录互不可见。

注册、登录和保存资料不依赖小红书进程或模型服务。执行真实小红书任务时，还需按[模块说明](../backend/src/baoyan/modules/xiaohongshu/README.md)启动连接器和 worker；智能调研需要有效模型配置。

## 本机邮件与真实邮件

本机开发使用私有邮件文件验证流程：注册、重新发送验证邮件和找回密码会在 `var/accounts/outbox/` 产生 `.eml` 文件，收件人的真实邮箱不会收到这些邮件。用支持 `.eml` 的本机邮件客户端打开对应邮件，访问其中链接即可验证；链接放在 URL fragment 内，不随页面请求发给服务器访问日志。不要把验证链接、找回密码链接或邮件文件提交到 GitHub、截图公开或发进群聊。

正式上线需要配置实际 SMTP 发送服务与固定的 HTTPS 网站地址。生产配置不能退回本地邮件文件模式。邮件发送服务通常还要求验证发件邮箱或域名，按所选服务商的控制台步骤完成。验证和重置链接始终指向配置的网站地址，不由来访请求中的任意 Host 决定。

生产配置采用 `ACCOUNT_ENVIRONMENT=production`、`ACCOUNT_PUBLIC_ORIGIN=https://你的工作台域名`、`ACCOUNT_REGISTRATION_MODE=invite`、`ACCOUNT_MAIL_BACKEND=smtp`。同时设置独立随机的 `ACCOUNT_SECRET`（至少 32 字节）、`ACCOUNT_INVITE_CODE`（至少 16 字符）以及 `ACCOUNT_SMTP_HOST`、`ACCOUNT_SMTP_PORT`、`ACCOUNT_SMTP_USERNAME`、`ACCOUNT_SMTP_PASSWORD`、`ACCOUNT_SMTP_FROM`、`ACCOUNT_SMTP_SECURITY`。SMTP 安全模式只接受 `ssl` 或 `starttls`。示例中的域名不是实际配置值，不要把样例直接当生产配置使用。

初版的邀请码是运营者配置的共享内测码，发给需要试用的合作者。它不是逐人、单次、有有效期的邀请管理系统；如需撤回已注册用户的访问权限，不能仅更换邀请码。

## 香港新机的当前连接方式（2026-10-29已验证）

已复用阿里云官方[Workbench CLI](https://help.aliyun.com/zh/ecs/user-guide/use-workbench-cli-to-manage-ecs-instances)完成真实远程执行。工具由官方脚本下载并验证SHA256，安装在本机`/Users/yanxianglong/.local/bin/workbench`，版本1.0.4；阿里云CLI通过Homebrew安装，路径`/opt/homebrew/bin/aliyun`，版本3.3.14。阿里云CLI的yanluai-hk profile已完成[浏览器OAuth授权](https://help.aliyun.com/zh/cli/oauth-credentials)，Workbench的同名profile使用官方支持的AliyunCLI模式复用凭证，不额外创建或传递AccessKey。

凭证只保存在本机`~/.aliyun/config.json`；Workbench配置`~/.workbench/config.json`只指向同名profile。两配置文件权限0600、目录0700，不输出或提交令牌。OAuth继承登录身份权限，账号授权本身不扩大项目任务的操作范围，不因此擅自修改其他资源。新机连接/实例元数据在忽略的`var/deployment/hong-kong.json`，远程盘点在`hong-kong-inventory-2026-10-29.json`。使用时始终显式传`-P yanluai-hk -r cn-hongkong`，不依赖其他账号的默认profile。例：

```bash
/Users/yanxianglong/.local/bin/workbench -P yanluai-hk -r cn-hongkong -o json list ecs
/Users/yanxianglong/.local/bin/workbench -P yanluai-hk -r cn-hongkong -o json exec -i <香港实例ID> -c 'id -un'
```

实际核对：地域中国香港，规格ecs.e-c1m2.large（2核4GB），Ubuntu22.04.5 LTS、x86_64，系统Python3.10.12；根文件系统约39GiB、可用约34GiB；未安装uv/Node/npm/Docker/Nginx/Caddy，没有80/443/18080/18060监听，未部署研路应用。另以52字节合成文件核验上传/下载、SHA256一致，云机临时文件已删除，记录在忽略的var/deployment/workbench-transfer-check.json；这不是大型部署包吞吐测试。root命令成功不代表应用或小红书已可用。后续需准备Python3.12及应用环境，再部署网页/worker/MCP和公开入口。旧上海connection.json保持独立；此前SSH专用公钥尚未写入云机，Workbench已足够继续运维，不把密钥授权当必要前置。

## 当前已有服务器

2026-10-24 用户已确认购买网站域名 `yanluai.cn`，并提供阿里云 ECS 购买完成截图：上海地域、Ubuntu 24.04 64 位、2 vCPU/2 GiB、40 GiB 系统盘、3 Mbps 公网带宽。2026-10-25 已通过用户授权的 SSH 登录核对环境，并完成回环监听的云端内测部署。先使用现有机器做受限内测，再依据浏览器采集的真实内存消耗决定容量；前端可以本机构建后部署静态产物。

由于是中国内地节点，公开网站前需完成域名与 ICP 备案。阿里云[备案流程](https://help.aliyun.com/zh/icp-filing/basic-icp-service/user-guide/icp-filing-application-overview)及[直接 IP 访问说明](https://www.alibabacloud.com/help/zh/icp-filing/basic-icp-service/product-overview/icp-filing-requirements-for-a-regular-website)适用。备案准备期间先让应用只监听服务器 loopback，通过受限管理连接验证，不把未备案网站开放公网。

## 当前云端 SSH 内测版

2026-10-25 已将已有网页/API 和单任务 worker 部署到该 ECS，只通过 SSH 转发访问。账号与资料的真实 HTTP 冒烟检查、服务重启后的资料恢复通过；合成验收账号已清理。当前没有公开网站、真实邮件或完整采集/模型连接。

两项服务配置保存在 [`scripts/systemd/`](../scripts/systemd/)，已通过云机 `systemd-analyze verify` 并实际启动。使用无交互登录的系统用户 `yanluai`；代码在 `/srv/yanluai/current`，状态在 `/var/lib/yanluai`，root 私有环境配置在 `/etc/yanluai/workbench.env`。服务单位不包含任何登录密码或应用密钥。

日常查看和重启（在服务器执行）：

```bash
systemctl status yanluai-web yanluai-worker --no-pager
journalctl -u yanluai-web -u yanluai-worker -n 50 --no-pager
systemctl restart yanluai-web yanluai-worker
```

当前只监听 `127.0.0.1:18080`。本机建立转发后访问 `http://127.0.0.1:18080/`：

```bash
ssh -N -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -L 127.0.0.1:18080:127.0.0.1:18080 root@<服务器公网IP>
```

密码在 SSH 提示时由操作者输入，不能写进脚本或仓库。该链接依赖本机隧道；关闭隧道不停止云端 systemd 服务。启动本地开发前先核对端口归属，避免把云端数据集当作本机临时测试库。

前端在本机构建，无需在这台 2 GiB 云机安装 Node/npm。当前依赖由原锁文件导出并校验哈希后安装，构建 pure-Python 应用 wheel：

```bash
uv export --project backend --frozen --extra api --extra model --no-dev --no-emit-project --format requirements-txt --output-file var/releases/requirements-runtime.txt > /dev/null
uv build --project backend --wheel --out-dir var/releases
```

安装时使用 uv 0.11.2 创建 Python 3.12 环境，运行依赖经 `uv pip install --require-hashes -r <requirements>` 安装，必要时选区域镜像，但不改版本或跳过哈希；应用 wheel 单独 `--no-deps` 安装。当前使用 `/srv/yanluai/releases/<版本>/backend/.venv`，后续升级先准备新 release、检查文件/权限与依赖，再切换 current 并重启验收。应用数据留在固定状态目录；涉及 schema 升级时须先备份并设计迁移，不能只切代码目录。

当前环境为 development/local 邮件，注册验证链接留在云端 outbox。转成公开服务前，应按实际网站用途核对备案主体与服务条件，完成 SMTP、固定 HTTPS origin、生产密钥/邀请配置、反向代理及备份恢复验收。域名可由个人购买实名，不意味着任意产品服务都自动符合个人性质备案范围，按[接入商要求](https://help.aliyun.com/zh/icp-filing/basic-icp-service/support/faq-about-icp-filing-preparations)和实际省份规则核对。

## 你可以准备什么

1. 云服务器已购；确认是否能通过 SSH 或阿里云控制台登录，并核对服务器是否已有其他用途。域名和服务器继续归你自己的账号管理。
2. 用户已确认购买并完成 `yanluai.cn` 域名实名认证，ICP备案尚未开始。接下来核对备案省份、实际网站用途与主体条件，检查 DNS 服务器及解析状态；服务器以后更换时可以保留域名、调整解析。
3. 使用现有 2 核/2 GiB 服务器先验证基础服务和串行采集；登录后确认 CPU 架构、空闲内存和磁盘。后续升级依据实际监测，不重复购买服务器。
4. 准备一个可发送验证与找回密码邮件的 SMTP 服务。服务的账号和密钥填入服务器环境配置，不发到聊天或写入代码。

本机开发可以先继续。服务器服务商和地域已确定，接下来落实连接方式、域名/备案、SMTP 与部署；当前文档不是已完成的云端部署记录。

## 上线时的运行方式

现阶段适合网页/API、小红书 worker、浏览器连接器运行在同一台服务器。API 和 worker 需要访问同一份持久任务数据；只上传前端静态文件不能运行后台 Agent。进程启动管理、HTTPS 反向代理、磁盘持久化和备份随实际服务器配置落实，无须先创建一套空的 `infra/` 目录。

公开入口只提供网页与基于用户会话的业务接口，Python 服务绑定 loopback 或受限私网，由反向代理提供公开 HTTPS。内部脚本 API、MCP 端口、数据库和本地邮件目录不作为网页资源暴露。生产来源配置使用固定 HTTPS 域名，Cookie、跨站请求检查与反向代理配置一起验证。

初版网页按单进程运行，认证限流保存在进程内；反向代理后的连接来源额度由同一代理下的用户共享。网页端每个用户最多有 2 个排队或运行任务，整站最多 20 个。这个限制防止无限排队，不代表已实现每日用量、模型费用预算或计费系统。

换到云服务器后，需要在云端重新完成小红书登录并测试搜索、读取。云端网络和浏览器状态与这台电脑不同，本机验证成功不能替代云端验证。模型接口也需要在服务器上单独配置；账号注册成功不代表模型或采集连接已经可用。

邀请合作者前，用两个测试账号核对注册验证、登录退出、资料保存、任务提交与越权拒绝；再检查重启后资料与历史仍在、邮件可送达和备份可恢复。先邀请小范围用户试用，再依据实际任务量调整容量。

## 备案办理中的当前待确认项

2026-10-28 新机连接核对：用户已提供IP；TCP22实测可达，SSH标识为Ubuntu OpenSSH_8.9p1。root加本机原有身份认证被拒绝（publickey），未取得任何云机登录权限。项目专用ed25519密钥已在本机生成，私钥仅本机保存、未输出或上传；连接元数据/首次主机指纹和公钥授权脚本分别在忽略的var/deployment/hong-kong.json与hong-kong-authorize-key.sh，文件权限0600，目录0700。主机指纹是SSH首次所见，未作独立控制台比对。下一步让用户打开此新实例的远程连接/Workbench，根据实际登录账户授权公钥；尚未在云机执行脚本、修改凭据、部署、改DNS或停旧机。不再要求用户理解密码/密钥选择题，也不要求将密码/私钥粘贴进聊天。

2026-10-28 后续已由用户确认试用开通，进入香港新实例连接准备。已询问公网IPv4与登录方式（密码、密钥对或未设置），没有要求密码/私钥发聊天。推荐截图第二行经济型e、2核4GiB、40GiB，参考0.306元/小时、约980小时；按[官方试用规则](https://help.aliyun.com/zh/ecs/user-guide/ecs-free-trial)，个人额度300元、每小时抵扣上限0.833元，3个月是有效期，连续可用时长按实际消耗计算，公网流量独立计量。Ubuntu22.04也可部署，需要另准备Python3.12；系统、配置和地域仍待SSH实核。现有var/deployment/connection.json属于旧上海实例，新香港连接另记，不能凭旧元数据部署到原机。没有取得新IP、登录成功、开启公网网站或迁移旧数据。

2026-10-28 最新决定：用户已选中国香港新机路线，尚未确认购妥，下面的内地备案和过户记录保留历史背景，不再作为这次部署前置。推荐2核4GB、Ubuntu24.04、x86_64，先按月测本人/同事访问和真实小红书采集，再决定续费。用户询问99元/年优惠后，已通过[官方99计划页面](https://www.aliyun.com/activity/ecs/99program)的活动规则弹窗核实：配置为ECS经济型e、2核2GB、3M固定带宽、40GB ESSD Entry，适用北京、杭州、上海、呼和浩特、深圳、成都、河源、乌兰察布、广州、青岛，不含中国香港/新加坡。截图在本机忽略目录`var/deployment/aliyun-99-plan-rules-2026-10-28.png`。没有核实到香港4GB的99元/年官方活动，不能推断绝对没有其他优惠；[学生权益](https://university.aliyun.com/)及香港ECS新用户试用只是待核对候选，用户资格、抵扣范围和实付价未验证。没有代用户登录或购买。

2026-10-28 最新选购讨论：用户在新加坡轻量套餐页面看到“免备案”，重新比较香港/新加坡路线，未确认购买。按[阿里云说明](https://help.aliyun.com/zh/icp-filing/basic-icp-service/product-overview/faq-about-icp-filing-applications-in-different-scenarios)，非内地服务器整站部署无需ICP备案，仍应区分公安联网备案等适用要求。网页及对外API部署在选定节点，yanluai.cn可保留；若后续迁回内地再按内地备案办理。官方[网络说明](https://help.aliyun.com/zh/simple-application-server/product-overview/regions-and-network-connectivity)提示内地至香港/海外轻量可能高延迟、丢包乃至无法连接，香港与新加坡需实测，不以距离保证线路质量。可先按月购买验证网络与真实小红书登录/采集，再决定续费；该路线不存在为申请内地ICP备案而购买一年套餐的前提。用户尚未选择最终地域，旧机也未授权退订或迁移。

2026-10-27 最新资源决定：用户表示现有服务器不好过户，改为本人在阿里云购买新机，当前仅请求推荐，尚未确认付款或实例信息。建议轻量应用服务器通用型2核4GB、x86_64、Ubuntu 24.04系统镜像、50GB以上系统盘、内地地域（优先上海）、包年1年并含公网网络，购买账号与备案账号一致；这是串行内测起步配置的工程判断，完整浏览器容量需实测。官方[创建说明](https://help.aliyun.com/zh/simple-application-server/user-guide/create-a-server)与[可备案资源要求](https://help.aliyun.com/zh/icp-filing/basic-icp-service/user-guide/overview/)应在结算时再核对。账号优惠与续费价格以登录后结算页为准，不把社区报价当实际可购报价。新机尚未部署，旧机未授权停机、退订或释放；下文过户讨论是此前核对过程，已非优先路径。

2026-10-27 后续填写进展：用户正在填写网站名称、用途及接入信息，并明确备案账号和服务器购买账号不同，尚未确认订单提交。已提供“研路助手”作为待审核名称候选及真实的个人开发/受邀内测用途说明，用户未确认最终网站名称或个人备案获批。

用户随后明确服务器位于**同事的个人实名认证账号**下，不是企业账号或本人另一账号；跨账号服务码授权这条路径不适用。先请同事在“费用与成本 → 资源过户 → 可过户资源”查看现有 ECS 的资格和提示。原截图显示实例创建于 2026-10-23，10月27日可能仍在创建未满5天限制期；满5天也不代表活动、账户或其他实例限制自动满足。尚未确认实例可过户，也没有批准停机、过户或新购。

跨账号接入按[现行授权规则](https://help.aliyun.com/zh/icp-filing/basic-icp-service/user-guide/apply-for-service-identification-numbers-for-free/)核对：授权服务器账号必须为企业实名认证账号（不含个体工商户），接收备案账号可为个人；个人账号自用服务码不受此跨账号限制。账号不同不能直接假设让同事复制服务码即可。本项目已确认是同事个人账号，先核对[ECS资源过户](https://help.aliyun.com/zh/ecs/user-guide/how-to-cross-account-transfer-migration-ecs-instance)资格再选方案。过户需停机，实例创建未满5天、部分活动实例等存在限制，安全组/VPC需处理；未授权过户、停机或重新购买，不预先执行。服务码授权方为企业不代表接收方必须企业备案，网站用途适用性另审。

2026-10-27 用户明确初期仅本人和同事在线体验，不对其他人开放注册，并希望修改后迅速发布到云端。这是团队内测需求。当前配置只支持 `open`/`invite`，需要补充严格关闭注册及受控开通团队账号；发布自动化也尚未实现。构建产物发布与运行数据分开，代码更新不能覆盖账号、任务或私有配置。等待备案期间继续使用 SSH 等私有管理连接；不能仅以登录页或关闭注册宣称公网网站免备案。

当日复核的[阿里云办理流程](https://help.aliyun.com/zh/icp-filing/basic-icp-service/user-guide/icp-filing-application-overview)：进入[官方备案入口](https://beian.aliyun.com/)，基础校验 → 主办者信息 → 网站及接入信息 → 本人上传资料和真实性核验 → 提交订单 → 接入商初审 → 工信部短信核验 → 管局审核。初审约 1–2 个工作日，管局一般 1–20 个工作日，以实际为准。省份、主体、域名持有者及工具服务的适用性先按真实情况核对；同账号 ECS 可由系统校验，跨账号按页面核对服务码。备案通过后完成 DNS/HTTPS、页脚备案号和开通后的公安联网备案。此处为办理指导，没有代为提交订单或身份资料。

2026-10-25 用户确认域名实名完成、ICP备案未开始，之前已说明暂无公司或个体营业执照。用户已确认身份证证件地址为北京，当前应核对实际网站用途能否适用北京个人性质备案，不直接要求申请公司，也不保证个人备案一定可用。服务器位于上海不代表主办者必须在上海备案；跨省条件按实际省份要求核对。

接入商[备案类型说明](https://help.aliyun.com/zh/icp-filing/how-to-choose-the-record-type)区分个人内容分享与产品/行业服务，[网站信息填写说明](https://help.aliyun.com/zh/icp-filing/basic-icp-service/user-guide/fill-in-website-information)要求网站名称和内容真实匹配。研路当前是有账号、资料保存及查询/AI整理能力的产品形态，不能为了申报按不存在的博客内容描述。正式提交前由阿里云备案人员结合省份确认适用主体、服务内容及材料；用户本人在[官方入口](https://beian.aliyun.com/)完成身份和真实性核验。SSH 内测与开发可继续，不提前开通公开网站。

### 北京规则与本轮办理动作

2026-10-25 用户确认身份证证件地址为北京，按[阿里云北京规则](https://help.aliyun.com/zh/icp-filing/icp-filing-regulations-for-beijing/)核对。该说明提供个人备案通道，要求申请者成年、使用本人身份证、域名持有者与主办人一致并完成人脸核验；个人备案主体不能直接变更为其他个人或企业。材料有效期、联系方式、名称和实际用途以当前页面及审核要求为准，不能把服务器在上海误当作必须使用上海主办者。

研路的产品形态是否适用个人备案尚无明确预审答复，先由用户本人通过阿里云备案咨询说明真实用途，确认主体与名称填法，再正式提交。可供用户自行发送的说明草稿：

> 我是个人开发者，拟使用 yanluai.cn 提供保研辅助网页工具，具备账号注册、个人资料保存、公开经验信息检索和 AI 整理功能。目前计划先邀请少量合作者内测，没有付费功能。我的证件地址在北京，服务器在阿里云上海。请确认是否适用北京个人性质备案；若适用，网站名称、服务内容和备注应如何如实填写？若不适用，需要哪类实际运营主体和材料？

此文本只供用户审核后自行咨询，助手未代发消息、创建备案订单或提交身份资料。确认口径后，用户在[ICP备案控制台](https://bsn.console.aliyun.com/)按真实主体操作；证件与人脸/短信核验在官方页面完成。后台开发与 SSH 内测继续，不因等待这一步而描述为已经公开上线。

### 快速公开试用的部署路线待对齐

2026-10-25 用户质疑备案复杂度，希望明确能否直接使用域名公开上线。需清楚区分已经完成的云端 SSH 内测与对公众提供域名服务：

- 沿用上海：公开前完成 ICP 备案；期间继续开发和私有内测。直接用 IP、换端口或加域名不能代替这一要求，见[官方场景说明](https://www.alibabacloud.com/help/zh/icp-filing/basic-icp-service/product-overview/icp-filing-requirements-for-a-regular-website)。
- 香港等非内地节点：可评估将网页和对外 API 的整套服务部署过去，以省去中国内地服务器的 ICP 备案等待；其他适用要求仍按实际业务落实，不能宣传成无需任何手续。不是只把静态前端或代理放到外部、实际网站/API仍由上海提供，见[阿里云备案说明](https://help.aliyun.com/zh/icp-filing/basic-icp-service/user-guide/icp-filing-application-overview)。
- `yanluai.cn` 可以保留，部署地区调整不要求重新取名或另买域名。现有 ECS 不能直接更改地域，需新资源或迁移并核对费用，见[跨地域 FAQ](https://help.aliyun.com/zh/ecs/cross-region-usage-faqs)。

当前只核实方案，用户尚未选择路线；没有新增购买、退款、释放服务器、修改 DNS 或公开网站。不要因用户追求速度就擅自改变已购资源或宣称完整采集/模型/邮件已就绪。
