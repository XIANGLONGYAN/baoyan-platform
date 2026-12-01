# 消息速递本地验收

本轮把公众号查找和添加集中在顶部「管理关注」：输入公众号名称、文章标题或微信文章链接，核对候选后关注。主页面按公众号展示文章和未读状态。学校、学院继续使用自由输入，并可先查找官网来源再确认采用。

## 启动

在仓库根目录执行：

```powershell
uv sync --project backend --extra api --extra model --extra message-sources --frozen
cd frontend
npm ci
npm run build
cd ..
backend/.venv/Scripts/python.exe scripts/run_message_digest_local.py --with-werss
```

`--with-werss` 需要先安装下面的上游服务；已有服务可不加此参数，在进程环境中配置来源地址与凭据。脚本也会读取本仓库私有 `var/message-digest-local/werss.env`。

打开 [本地消息速递](http://127.0.0.1:18180/research/messages)。账号及随机密码在 `var/message-digest-local/login.json`。此账号仅用于独立本地数据库，与线上账号无关。网页、worker、来源服务均监听本机；关闭启动脚本会结束它启动的子进程。再次启动保留关注、已读状态和文章。日志在同一私有目录。

原有 worker 的进程互斥锁补充了 Windows 支持，本地脚本运行实际 Huey worker。Linux/macOS 继续使用原来的 flock 互斥。

## 安装来源服务

复用 [rachelos/we-mp-rss](https://github.com/rachelos/we-mp-rss)，本轮核对版本 1.5.3。上游源码、依赖和数据库只保存在忽略的 `var/`，不随本功能提交：

```powershell
git clone https://github.com/rachelos/we-mp-rss.git var/vendor/we-mp-rss
git -C var/vendor/we-mp-rss checkout 8fe5bf93874383b5956026f3747885e3674b1857
uv venv var/vendor/we-mp-rss/.venv --python 3.12
uv pip install --python var/vendor/we-mp-rss/.venv/Scripts/python.exe -r var/vendor/we-mp-rss/requirements.txt
```

启动脚本初始化独立上游数据库、随机操作员密码和长期 AK/SK。上游额外定时任务关闭，由工作台 Huey 发起刷新。浏览器扫码入口为 [本机 WeRSS](http://127.0.0.1:18081)，操作员用户名和随机密码在 `var/message-digest-local/werss-operator.json`；登录后进入上游的扫码授权入口，使用具备微信公众平台登录权限的微信账号完成授权。该步骤授权采集来源，不会替用户在个人微信里关注公众号。

上游认证分两层：AK/SK 允许工作台调用本机服务；微信扫码允许来源服务查公众号、获取文章。AK/SK 配置成功不等于微信已授权。上游访问令牌有时效，后台任务优先使用 AK/SK；需要撤销时在上游撤销对应密钥。

## API 与配置

服务端配置，不传给浏览器：

```dotenv
BAOYAN_WERSS_URL=http://127.0.0.1:18081/api/v1/wx
BAOYAN_WERSS_ACCESS_KEY=由上游生成
BAOYAN_WERSS_SECRET_KEY=由上游生成
BAOYAN_WERSS_POLL_SECONDS=900
# 已有部署也可使用 BAOYAN_WERSS_TOKEN；它有过期时间。
```

工作台接口均位于 `/web-api/information-search`，要求已登录工作台：

| 接口 | 行为 |
| --- | --- |
| `GET /wechat-provider/status` | 服务配置状态 |
| `POST /wechat-provider/discover`，`{query}` | 搜索账号、识别文章发布者；返回当前用户的一小时候选票据 |
| `POST /wechat-provider/confirm`，`{candidate_id}` | 确认关注并开启新关注的后台更新 |

沿用原有关注、暂停、移除、文章流和已读接口。重复确认同一发布者复用原关注；旧 `biz:` 关注原地升级并保留暂停、历史和 ID。WeRSS 来源默认每15分钟检查一次，可用 BAOYAN_WERSS_POLL_SECONDS 调整为300—86400秒；其他来源仍每日检查。现有 Huey 每五分钟领取到期关注。首次关注后等下一次队列领取即可；网页不需要保持打开。采集只刷新最近一页，上游库读取最多一千条；这不是全量历史回补服务。

名称搜索来自上游公众平台搜索；文章链接通过上游 `/mps/by_article` 提取身份。文章标题先查上游文章库；配置现有 DeepSeek 官网检索所用服务后，会额外查公开文章并核实发布者。没有配置时页面显示本次标题检索范围。模型检索可能产生原有服务费用。

## 验证与验收

```powershell
backend/.venv/Scripts/python.exe -m pytest backend/tests/test_werss.py backend/tests/test_information_search_follows.py backend/tests/test_wechat_preferences.py backend/tests/test_wechat_search.py -q
backend/.venv/Scripts/python.exe frontend/tests/message_digest_browser.py
backend/.venv/Scripts/python.exe scripts/check_message_digest_live.py
```

`message_digest_browser.py` 使用真实网页、Cookie API、SQLite 和关注调度，外部 WeRSS 响应为明确的测试样本；结果和桌面/手机截图在 `var/message-digest-proof/`。

`check_message_digest_live.py` 不替换上游，验证已运行本地站的实际来源调用；不创建真实关注。支持重复传 `--query` 检查名称、标题和文章链接，报告在 `var/message-digest-local/live-proof/`。

2026-12-01 实测：真实 WeRSS 操作员登录成功，生成长期 AK/SK 后读取文章列表成功；真实公众号搜索返回需要重新扫码授权，工作台返回并展示 `WERSS_AUTH_REQUIRED`。桌面 1440px 和手机 375px 页面无横向溢出。公众号真实搜索成功、真实新文章定时入箱、公开标题搜索仍需完成外部授权/配置后核验。尚未提交 PR、尚未部署。

扫码生成：已通过上游真实 /auth/qr/code 取得微信公众平台二维码，并在本机图片窗口弹出。修复上游登录过程中额外请求头导致的二维码加载超时：本地启动关闭登录浏览器的额外请求头/脚本注入，保留正常微信登录。用户扫码确认后才能继续真实来源验收。


## 微信文章接口限流（2026-12-01 实测）

授权成功后，真实公众号名称搜索成功并确认关注，但文章列表接口返回业务码200013（freq control）。真实入箱仍未成功。启动脚本自动应用经过上游commit校验的限流补丁，避免来源服务隐藏重试与空列表假成功。工作台保留WERSS_RATE_LIMITED，至少退避60分钟；正常检查仍为15分钟。后台自然执行恢复后再验证真实文章入箱、去重和推送延迟。不会通过反复请求、换账号或更换IP规避限制。


### 共享冷却与补丁部署校验

频控200013触发部署内共享冷却：所有使用同一WeRSS上游的用户和公众号暂停领取，其他来源继续运行。冷却写入SQLite，重启保留；升级时已有单条WERSS_RATE_LIMITED的退避时间会合入共享状态。上游本地最小刷新间隔40402只作FOLLOW_SOURCE_BUSY短时顺延，不当成微信全局频控。补丁工具以完整预期源码比对幂等；包含补丁片段但有其他修改时拒绝覆盖。

整合回归：WeRSS、补丁、原有关注及微信偏好共60项通过，外部接口均为明确模拟。本次没有手工刷新真实受限接口，不能据此宣称真实文章入箱恢复。
