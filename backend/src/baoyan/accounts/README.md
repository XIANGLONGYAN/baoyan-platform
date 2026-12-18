# 账号与个人资料

已实现邮箱注册、验证后登录、退出、请求重新验证、忘记/重置密码、当前用户与个人资料。登录采用 FastAPI Users 的数据库会话和 HttpOnly Cookie；密码使用库默认的 pwdlib/Argon2。账号数据库与小红书任务数据库分开，业务模块只使用验证得到的用户 UUID，不读取密码或会话表。

实现参考 [FastAPI Users SQLAlchemy](https://fastapi-users.github.io/fastapi-users/latest/configuration/databases/sqlalchemy/)、[数据库会话](https://fastapi-users.github.io/fastapi-users/latest/configuration/authentication/strategies/database/)与[用户管理](https://fastapi-users.github.io/fastapi-users/latest/configuration/user-manager/)。依赖版本锁定为 15.0.3。该项目进入维护模式，仍进行安全和依赖更新，不应依赖它提供新的产品功能；将其限制在此目录，以便以后迁移。没有自己实现密码散列、令牌签名或随机令牌算法。

## 装配

```python
from baoyan.accounts import Accounts, AccountSettings

accounts = Accounts(AccountSettings.from_env())
app.include_router(accounts.router)  # 自带 /web-api 前缀
# 在应用 lifespan 调用 await accounts.init() 和 await accounts.close()
# 接口依赖 Depends(accounts.current_user) 得到 active + verified 用户。
```

构造对象及生成 OpenAPI 不会创建真实账号文件。私有目录默认 `var/accounts`，包括 `accounts.sqlite3`、开发签名密钥 `secret`、本地邮件 `outbox/*.eml`。目录权限 0700，数据库、密钥、邮件文件 0600，不随 Git 提交，不通过网页提供。备份中包含个人资料、密码散列和有效会话，必须作为私有数据管理。SQLite 使用 WAL；备份应使用 SQLite backup API 或在停服务后备份，不能只随意复制运行中的主文件。

账号 schema 初始版本为 `PRAGMA user_version=1`；初次创建仅限空数据库，已有版本不覆盖。后续表结构变化需要显式迁移，未知版本启动时拒绝运行。

## 接口

| 接口 | 数据与结果 |
| --- | --- |
| `GET /web-api/auth/config` | 注册模式、邮件模式；不返回任何密钥 |
| `POST /web-api/auth/register` | JSON `email,password,display_name,invite_code?`；201，自动请求验证邮件 |
| `POST /web-api/auth/login` | OAuth 表单 `username,password`；204，设置 Cookie |
| `POST /web-api/auth/logout` | 204，删除服务端当前会话和 Cookie |
| `POST /web-api/auth/request-verify-token` | JSON `email`；202 |
| `POST /web-api/auth/verify` | JSON `token`；当前已验证用户数据 |
| `POST /web-api/auth/forgot-password` | JSON `email`；202 |
| `POST /web-api/auth/reset-password` | JSON `token,password`；200，原子更新密码并删除所有会话 |
| `GET /web-api/auth/me` | `id,email,is_verified,display_name` |
| `GET/PATCH /web-api/account/profile` | 当前用户的 `display_name,university,major,graduation_year,target_direction,bio` |

密码长度 10–128 个字符，显示名 1–80，学校/专业/目标方向最多 160，简介最多 2000，毕业年份可空或 2000–2100 整数。PATCH 可只传修改字段，只有毕业年份接受 null。邮箱统一规范化、大小写折叠；不支持通过资料接口改邮箱、密码、身份或权限。没有任意用户 ID 查询、用户列表或管理接口。注册和资料请求中的权限字段直接拒绝。

邮件验证和重置令牌有效期 1 小时，使用不同 audience；验证成功不能重放，重置后旧密码指纹令牌失效。条件更新阻止并发重放，登录会话创建同时核对密码快照，避免重置过程中旧密码登录绕过会话撤销。Cookie 名称 `baoyan_session`，Path `/web-api`，HttpOnly、SameSite=Lax，生产环境 Secure；默认固定 7 天会话，无滑动续期。每次请求核对用户是否活跃且已验证。

## 配置与邮件

`AccountSettings.from_env()` 读取以下变量：

- `ACCOUNT_ENVIRONMENT`：`development`（默认）或 `production`。
- `ACCOUNT_PUBLIC_ORIGIN`：默认 `http://127.0.0.1:18080`，只能是无路径的来源。
- `ACCOUNT_DATA_DIR`：私有持久目录，默认仓库 `var/accounts`。
- `ACCOUNT_REGISTRATION_MODE`：`open`（默认开发）、`invite` 或 `closed`。`closed` 在后端拒绝公众注册。
- `ACCOUNT_INVITE_CODE`：内测共享邀请码；生产至少 16 字符，配置变更不撤销已有用户。
- `ACCOUNT_SECRET`：至少 32 字节随机密钥；开发缺失时写入私有文件，生产必须显式设置并持久保管。更换使未使用的验证/重置链接失效，不自动删除数据库会话。
- `ACCOUNT_MAIL_BACKEND`：`local`（开发默认）、`smtp` 或 `disabled`；停用邮件仅允许搭配 `closed`。
- `ACCOUNT_SMTP_HOST/PORT/USERNAME/PASSWORD/FROM/SECURITY`：SMTP 配置，默认端口 465、安全模式 `ssl`，也支持 `starttls`；两者都验证 TLS 证书并要求账号密码。

生产模式要求公开 HTTPS 来源和显式密钥。公开上线可使用 `open` 加完整 SMTP，注册后必须完成邮箱验证；团队内测可使用 `invite` 加 SMTP，或使用 `closed` 配合管理员开通。生产不能使用开发 `local` 邮件。开发模式仅接受 loopback 来源。

本地开发不需要邮件服务：注册后，在私有 `outbox` 中用邮件客户端或文本编辑器打开 `.eml`，使用其中链接。链接令牌放在 fragment 中（`/verify-email#token=...` 或 `/reset-password#token=...`）；网页应读入后立即清除地址栏中的 fragment，不能上传到分析或日志服务。需要自动寄信时接 SMTP；严格关闭注册的团队内测可以使用下面的本机管理员流程。

## 关闭注册的团队账号

设置 `ACCOUNT_REGISTRATION_MODE=closed`、`ACCOUNT_MAIL_BACKEND=disabled` 后，页面不提供注册或邮件找回表单，注册 API 返回 403。邮件请求保持统一 202 且不发信。管理员在服务器私有环境下开通账号：

```bash
baoyan-accounts create --email you@example.com --name 你的称呼
baoyan-accounts reset-link --email you@example.com
```

以上是示例，替换为本人确认的真实登录邮箱。命令只返回用户编号、私有链接文件路径及有效期，不把密码或令牌打印到日志；链接文件在账号数据目录的 `operator-links/`，权限0600，目录0700。管理员把一次性链接交给本人设置密码；后台复用 FastAPI Users 的重置令牌，1小时失效，使用后旧链接失效且撤销原会话。开通时由管理员确认身份并标记账号可用，不声称已验证邮箱所有权；不对外提供管理员 HTTP 接口或任意邮箱开通能力。已有账号不能通过 create 覆盖，需用 reset-link。需要自助邮件验证/找回时再配置 SMTP。

重新验证和忘记密码始终采用统一 202 响应；邮件失败只记录通用服务错误，不包含邮件地址或令牌。注册失败仍采用库的“账号已存在”提示，因此第一版并非完全防注册枚举的系统。注册成功但寄信失败可修复邮件配置后重新请求验证。网页公共入口必须统一实施来源/Host/自定义请求头检查、请求大小限制、限速、禁止缓存和脱敏校验错误；这些由 `baoyan.web` 负责，不应将账号 router 单独裸露到公网。

## 验证与后续

运行 `uv run --project backend --extra api --extra model --frozen pytest backend/tests/test_accounts.py`。测试使用真实 SQLite 和认证库，覆盖验证、会话撤销、密码重置并发、资料隔离、重启持久化、非法输入、私有文件权限、配置拒绝与邮件故障脱敏；不发送真实邮件。

本轮未实现管理员 UI、逐人邀请管理、微信/短信/OAuth 登录、修改邮箱、支付、多组织、自动清理开发邮箱、多进程/分布式限速。材料模块负责文档上传和私有文件下载，账号模块不直接持有文件。适用单进程小规模上线；SQLite schema 升级、对象存储迁移与邮件送达监控随真实需求推进。会话过期在请求时生效，历史过期行在服务启动时清理。
