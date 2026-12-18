# 账号、个人资料与部署

更新：2026-11-01。[香港团队内测站](https://yanluai.cn)已上线，关闭注册，账号与资料保存可用，GitHub自动发布已实际成功。**小红书采集与模型尚未接通，当前显式禁用。** 最新验收与后续工作见[项目状态](project-state.md)。

## 发布前启动检查

[部署脚本](../scripts/deploy.py)在切换 `current` 前用候选版本的解释器和服务账号装配路由，并进入和退出应用生命周期。启动检查使用独立临时目录和临时数据库，结束后清理。若候选版本在切换后仍未通过健康检查，脚本恢复上一版指针，重置服务启动失败状态，重启网页、后台任务与导师服务，并核对健康接口的旧版本号。回滚成功后该次发布依然标为失败。

## 代码与数据

前端负责页面，后端 `accounts/` 复用FastAPI Users管理账号、密码校验、会话与资料。业务模块使用经过验证的网站用户UUID，分别检查任务归属，不维护第二套网站账号。浏览器使用HttpOnly Cookie，不持有模型密钥、MCP Cookie或内部API令牌。

GitHub只保存程序、数据模型、依赖锁与配置样例。云端账号、资料和会话在 `/var/lib/yanluai/accounts/accounts.sqlite3`；小红书任务/队列在 `/var/lib/yanluai/xhs-app`；连接器登录状态预留在 `/var/lib/yanluai/xhs-mcp`。发布切换代码目录，不替换这些数据。删除账号库会丢失原身份与任务关联。

个人资料包括称呼、本科学校、专业、预计毕业年份、目标方向和简介。资料编辑不改变邮箱、密码或权限，目前也不会自动注入模型。文件上传、解析、组织协作、付费与管理界面尚未实现。

网站账号与小红书账号是两套身份：团队成员登录网页，后台未来共用运营者配置的小红书采集账号。原脚本 `internal` 任务不自动分给网站用户；内部Bearer API不挂载在公开网页入口。

## 当前团队账号方式

当前生产配置：

```dotenv
ACCOUNT_ENVIRONMENT=production
ACCOUNT_PUBLIC_ORIGIN=https://yanluai.cn
ACCOUNT_REGISTRATION_MODE=closed
ACCOUNT_MAIL_BACKEND=disabled
XHS_COLLECTION_ENABLED=0
```

服务端另有固定随机 `ACCOUNT_SECRET` 和私有数据目录，真实值只保存在root0600的 `/etc/yanluai/workbench.env`，不打印或提交。Secure Cookie、固定来源和反向代理配置已经验收。

公开注册API返回403，页面不展示注册表单。服务器管理员使用 `baoyan-accounts create` 开通指定成员，生成1小时有效的一次性密码设置链接，链接只写入私有文件；用户自行打开并设置密码。已有账号可由管理员用 `reset-link` 生成新链接，成功设置后旧链接不可重放、旧会话撤销。具体命令见[账号模块说明](../backend/src/baoyan/accounts/README.md)。

该方式由管理员确认成员身份，不等于向邮箱发送验证码或证明其持有邮箱。当前无真实邮件发送，忘记密码需联系管理员；不要替用户编造默认密码。本人账号已开通并实际登录，使用自行设置的密码即可。

## 本机开发与邮件

安装、构建与启动见[前端说明](../frontend/README.md)。本机默认可以使用：

```dotenv
ACCOUNT_ENVIRONMENT=development
ACCOUNT_PUBLIC_ORIGIN=http://127.0.0.1:18080
ACCOUNT_REGISTRATION_MODE=open
ACCOUNT_MAIL_BACKEND=local
```

开发账号在 `var/accounts/`，验证/重置邮件写入私有 `outbox/*.eml`，不会真的发邮件。用邮件中的链接验证后登录；链接含秘密，不提交、不公开截图。已有 `.env` 不覆盖，真实配置不写入 `VITE_*`。

可选的生产邀请注册采用 `invite` + `smtp`，需要显式密钥、邀请码、SMTP主机/端口/账号/密码/发件地址及 `ssl` 或 `starttls`。当前closed内测不要求SMTP；disabled邮件只允许配合closed。生产不能使用开发local邮件。共享邀请码不等于逐人、单次邀请系统，改邀请码不会撤销已有用户。

公开上线使用 `open` + `smtp`。注册接口会创建未验证账号并发送一次性邮箱验证链接，完成验证后才允许登录。公开注册前必须先配置可用的发件域名、SPF/DKIM/DMARC、退信监控和限流；不能把 `local` 邮件或 `disabled` 邮件用于公开注册。`invite` 和 `closed` 仍保留给分批内测。

## 香港连接与服务

实际资源为用户本人账号下的中国香港ECS试用，2核4GB、Ubuntu22.04.5、x86_64。系统Python3.10保留，应用独立使用Python3.12。uv0.11.2、Caddy2.11.7已安装；前端由本机/CI构建，无需云机安装Node或Docker。

通过官方[Workbench CLI](https://help.aliyun.com/zh/ecs/user-guide/use-workbench-cli-to-manage-ecs-instances)运维，Workbench1.0.4复用阿里云CLI3.3.14的同名OAuth profile。凭证留在本机 `~/.aliyun/config.json`，Workbench配置只引用profile；文件0600、目录0700。示例：

```bash
/Users/yanxianglong/.local/bin/workbench -P yanluai-hk -r cn-hongkong -o json list ecs
/Users/yanxianglong/.local/bin/workbench -P yanluai-hk -r cn-hongkong -o json exec -i <香港实例ID> -c 'systemctl is-active yanluai-web yanluai-worker caddy yanluai-backup.timer'
```

实例元数据在忽略的 `var/deployment/hong-kong.json`，不依赖SSH密码或另建AccessKey。`var/deployment/connection.json`属于上海旧机，不能混用。

- Caddy提供80/443与有效HTTPS，反代到 `127.0.0.1:18080`；DNS已解析至香港。
- `yanluai-web`、`yanluai-worker`、`caddy`、`yanluai-backup.timer` 均实际运行，应用以无sudo的系统用户yanluai执行。
- `/srv/yanluai/releases/<完整SHA>` 保存版本，`/srv/yanluai/current`切换；数据目录固定保留。
- `/health`的revision用于核对发布版本，scope为 `api_process_only`，不证明MCP、登录或模型健康。
- 内部脚本API、MCP端口、数据库和私有邮件目录不对公网开放。

## 提交后的自动发布

已按用户确认将协作与发布入口统一为main。功能PR只做后端、前端和打包检查；main检查通过后，将同一份构建包交给独立发布job，经阿里云OIDC短期凭证和Workbench上传切换，再核对公开HTTPS revision。发布凭证不交给PR检查job，其他分支不发布。可手工重新发布main。10月29日旧内测流程首次成功约102秒，新main流程的实际验收见[项目状态](project-state.md)；配置详见[GitHub说明](../.github/README.md)。

发布先备份数据，保留近3个代码版本及回退版本；新版本本机健康检查失败时切回原代码，不覆盖数据库。

每次发布最先清理 `/srv/yanluai/incoming` 里的旧上传包（保留本次和最近 3 次的安装包与部署脚本，其他文件不动）并执行 `apt-get clean`，然后检查普通账号可用的磁盘空间，不足 1.5GB 时停止发布。ext4 为 root 预留约 5%，磁盘将满时 root 仍能安装，服务账号却已无法写入，所以按普通账号可用空间判断。接着用 apt 补齐 `fonts-noto-cjk`、`fontconfig` 和 LibreOffice 需要的系统库，这一步失败时不解包新版本、不改线上。LibreOffice 用的是官方构建 26.2.7.3，装在 `/opt/libreoffice26.2`：Ubuntu 22.04 自带的 7.3 版在无界面模式下打开任何 PPTX 都会崩溃（signal 6）。部署脚本从 TDF 官方存档下载固定版本的 deb 压缩包，核对大小和 SHA-256（该包有 LibreOffice Build Team 的签名，密钥 `C2839ECAD9408FBE9531C3E9F434A1EFAFEEAEA3`），只装无界面转换 Word/PPT 需要的 14 个包；已经装好就跳过。下载或安装失败只写进发布输出的 `office_release`，不阻止发布。网页与 worker 通过 `BAOYAN_SOFFICE` 使用这个版本，供材料模板把填好的 Word/PPT 转成 PDF 和预览图。新版本切换前，以 yanluai 用户用同一个 soffice 实际转换一份中文 Word 和一份中文 PPT，并从 PDF 读回中文，结果写进发布输出的 `office_check`，失败也不阻止发布。LibreOffice 不作为常驻服务，由应用每次转换时单独启动。2026-12-01 起改变 r2 申请表「不装 LibreOffice」的决定；申请表仍按原格式输出。发布会重启网页与worker，运行中的调研可能中断；没有零停机保证。schema变更须另设计迁移，不能把代码回退当作数据回滚。

### 学校与学院官网浏览器验收

首次发布跨来源检索，或升级锁定的 Playwright 版本后，管理员在工作台主机执行
`sudo python3 /srv/yanluai/current/scripts/deploy.py prepare-official-browser`。安装程序将匹配版本的 Chromium 放入服务专用目录，并以工作台用户执行动态页面测试。

登录正式工作台，打开「信息搜集 → 跨来源检索」，选择「学校 / 学院官网」，搜索「上海交通大学机械与动力工程学院 2026 预推免」。验收时确认结果标有「浏览器读取」，摘录来自学院正文，来源链接可打开。若标有「官网直读」，说明本次走了备用读取路径，需要单独排查浏览器。记录发布版本、实际来源和读取方式。

## 备份与验收

`scripts/deploy.py backup` 使用SQLite一致性备份并做完整性检查，同时复制 `/var/lib/yanluai/xhs-app/materials/files` 原文件、阅读产物和导师运行记录，并在 `backup.json` 记录哈希。同机 `/var/backups/yanluai` 保留近10份，包含私有环境配置，目录与文件严格限制访问。timer为北京时间每日04:15起、随机延迟最多5分钟；**异地备份尚未配置**，公开注册前必须完成隔离恢复和异地备份演练。

2026-10-29已在隔离临时目录恢复副本并核对合成资料，不改线上库。云端两个合成账号验证一次性密码链接、会话、资料隔离、服务重启与实际自动发布后的持久化；随后清理合成账号/会话/链接，保留本人账号，并再次备份。桌面及360px窄屏浏览器验收通过，截图留在本机忽略目录。

## 小红书上线还缺什么

1. 香港部署锁定的MCP与浏览器，配置后台服务并由操作者扫码登录。
2. 先少量验证不依赖模型的搜索和正文读取，再配置服务端模型API并验证总结及出处。
3. 完成网页、API、worker、MCP、模型真实闭环后启用采集开关。开关关闭时后端返回503、不入队，页面清楚显示不可用。

2026-10-06本机验证过底层搜索和正文；本机Cookie与配置不会随Git或自动发布迁移。当前没有云端真实研究效果验证，也没有OCR、持续订阅或账号池。

## 资源与历史边界

yanluai.cn已购买实名并上线香港。试用剩余额度和到期时间须在控制台核对，不把有效期当作连续免费时长。域名与服务器均继续由用户管理。

2026-10-25上海旧机的SSH内测保留为历史，旧机未停机/退订/过户，旧数据未自动迁移。此前内地ICP备案讨论不再作为当前香港部署前置；公安联网备案等后续适用手续仍需本人按实际用途落实，尚未提交相关材料。公司、商标不是本轮任务。早期连接与备案过程见Git历史，恢复工作优先使用当前状态。
