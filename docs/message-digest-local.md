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
# 公众号自动采集固定为北京时间每日12:00开始，不再采用旧POLL_SECONDS配置。
# 已有部署也可使用 BAOYAN_WERSS_TOKEN；它有过期时间。
```

工作台接口均位于 `/web-api/information-search`，要求已登录工作台：

| 接口 | 行为 |
| --- | --- |
| `GET /wechat-provider/status` | 服务配置状态 |
| `POST /wechat-provider/discover`，`{query}` | 搜索账号、识别文章发布者；返回当前用户的一小时候选票据 |
| `POST /wechat-provider/confirm`，`{candidate_id}` | 确认关注并开启新关注的后台更新 |

沿用原有关注、暂停、移除、文章流和已读接口。重复确认同一发布者复用原关注；旧 `biz:` 关注原地升级并保留暂停、历史和 ID。公众号持续关注在北京时间每日12:00后启动当天批次；晚启动只补当天。同一个稳定公众号身份只采集一次，再按各用户的持续授权分别投递；多个来源每五分钟依次领取一个，冷却和排队可能推迟完成。网页不需要保持打开，其他平台维持原有频率。首次成功的历史结果只建基线并显示在文章列表，后续新文章才入消息；已推送的文章不重复自动投递。采集只刷新最近一页，上游库读取最多一千条，不能保证补齐高频公众号两次日扫之间超出一页的历史。

主动搜索按本人、查询及来源配置缓存一小时，命中时不访问来源；曾推送过的文章仍可返回。共享冷却时未命中的查询不会调用来源或偏好模型。名称搜索来自上游公众平台搜索；文章链接通过上游 `/mps/by_article` 提取身份。文章标题先查上游文章库；配置现有 DeepSeek 官网检索所用服务后，会额外查公开文章并核实发布者。没有配置时页面显示本次标题检索范围。模型检索可能产生原有服务费用。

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

授权成功后，真实公众号名称搜索成功并确认关注，但文章列表接口返回业务码200013（freq control）。真实入箱仍未成功。启动脚本自动应用经过上游commit校验的限流补丁，避免来源服务隐藏重试与空列表假成功。当时工作台保留WERSS_RATE_LIMITED并至少退避60分钟；当时正常检查为15分钟。2026-12-02已改成下述每日批次，旧间隔不再适用。后台自然执行恢复后再验证真实文章入箱、去重和推送延迟。不会通过反复请求、换账号或更换IP规避限制。


### 共享冷却与补丁部署校验

频控200013触发部署内共享冷却：所有使用同一WeRSS上游的用户和公众号暂停领取，其他来源继续运行。冷却写入SQLite，重启保留；升级时已有单条WERSS_RATE_LIMITED的退避时间会合入共享状态。上游本地最小刷新间隔40402只作FOLLOW_SOURCE_BUSY短时顺延，不当成微信全局频控。补丁工具以完整预期源码比对幂等；包含补丁片段但有其他修改时拒绝覆盖。

整合回归：WeRSS、补丁、原有关注及微信偏好共60项通过，外部接口均为明确模拟。本次没有手工刷新真实受限接口，不能据此宣称真实文章入箱恢复。


## 2026-12-02 每日扫描与请求收敛验收

本轮仅微信公众号，微信读书试验已取消，不再要求其扫码。来源服务明确采用web公众号通道，关闭正文自动补采；MAX_PAGE=0禁止首次添加触发默认五页历史队列，显式update仍只取最近一页。独立部署上游也需设置MAX_PAGE=0、GATHER.MODEL=web、GATHER.CONTENT=False、GATHER.CONTENT_AUTO_CHECK=False和ENABLE_JOB=False。

每日批次按上海日期/稳定来源身份持久化，900秒全局租约避免不同来源并行；一个来源当天成功或失败都记账，不会每15分钟重跑。冷却或上游本地忙未消费该批次，恢复后可继续。远端调用与本地提交之间进程崩溃，租约恢复可能再次采集；用户消息依靠文章身份键保持幂等，不承诺远端调用严格一次。限流冷却独立为一小时，不随次日due延长，反复点击也不延长已有冷却。

实际组合源码146项后端回归通过，覆盖日界、晚启动、重启、同源双用户、串行租约、失败/忙/冷却、撤销/暂停/账号查询失败、基线、去重、已读/身份迁移、搜索缓存及原文关注保护。API类型、TypeScript与build通过；状态3项测试通过。新增页面说明后的最后浏览器/加载收据另记，不能把上述测试当作真实微信文章成功。

请求放大证据见[请求审计](reports/werss-request-audit.md)，缓存边界见[搜索缓存交接](reports/wechat-active-search-cache.md)。人工全文导入和独立经验搜集的公共阅读路径不等于WeRSS授权会话采集，未将所有网络读取一概拦截。


### 11:10实际加载收据

- 当前代码固定提交dd1a3a66a190148cb907fdb0587ca4eeaea98ef2（本地codex/message-digest-open-sources，未推送/未新建功能PR）。汇合日批次、搜索缓存与各入口冷却，修复日扫due误延长搜索冷却及下次检查时间误显示旧间隔。
- 实际组合源码147项后端回归通过，含每日策略11项。API类型一致性、TypeScript、build通过，状态3项通过。最终dd固定组合消息速递1280/375与旧邀请1440/375通过，平台连接1440/375此前在本轮eaf组合通过；所有内容样本均明确fixture，不写真实库。消息页显示北京时间12点与首次基线说明。
- 只停止本聊天18180网页，经Windows虚拟环境shim向上验证launcher祖先后退出自己的stack，没有按共享解释器广泛停进程。18项SQLite和10项私有文件备份到var/message-digest-local/pre-daily-scan-20261202，保留旧备份，再启动本地网页/worker/WeRSS。
- 11:10:36真实本机登录204，关注接口200；读取上游/configs只取安全字段，确认max_page=0、gather.model=web、gather.content=False、gather.content_auto_check=False、server.enable_job=False。未请求微信搜索/刷新，未重新扫码。wx.lic、账号secret、operator、AKSK、登录文件哈希不变；worker.lock被正常运行进程锁定，未据此报文件损坏。
- 实际唯一关注持续授权仍在，last_checked北京时间10:38:01、WERSS_RATE_LIMITED；API下次检查北京时间2026-12-02 12:00:00，check_interval_seconds86400。真实证据、个人文章、inbox、cursor均0，权限1。收据var/message-digest-local/daily-scan-loaded.json。来源18081当次PID27880、网页18180当次PID83756，仅为当次收据。
- 当天12点后每5分钟领取一个稳定公众号来源，跨用户共享一次采集并分别入箱；忙/共享冷却可顺延，当天真正尝试失败不自动再抓，晚启动只补当天。远端成功后提交前崩溃仍可能重采，用户通知幂等不重推。日扫只取最新一页，高频来源超出一页时补齐仍缺能力。
- 15分钟研发简报automation-5保持启用，新增mode=ro实际库/固定阶段错误读取，禁止采集、重试、写库、改代码或重启；只读运行状态能报告自然12点结果，不是后台继续编程。

未完成两类：①已有PR/主线收件箱基础在本地组合已验证，目前没有新证据证明某个待合现有PR能解除微信文章接口频控；管理员线上发布状态不由本轮代判。②本轮新日扫/缓存/入口保护虽已本地实现，仍需用户本地验收后新功能PR；真实首轮文章获取、后续自然新文入箱及实测延迟仍未通过，全部现有PR合入不能替代这项来源验证。微信读书已取消，不再列为待本人扫码事项。


### 2026-12-02 12点自然日扫真实执行与失败分类

只读源SQLite确认今日批次complete=1，last_checked北京时间12:01:05、FOLLOW_TEMPORARILY_UNAVAILABLE，下次2026-12-03 12:00；证据/个人文章/inbox/cursor均0。日扫已执行，不能继续说尚未到12点或把10:38错误当最新轮记录。

最新worker固定事件为refresh/TimeoutException，worker.log修改时间12:01:03.473607；源码refresh本机HTTP等待上限15秒。来源日志最新连续片段自12:00:48.734014起，3877行开始第一页，3885行更新失败出现新的200013/freq control；来源日志修改时间12:01:05.196647。只输出固定类别/时间/行号，不输出原始URL、Cookie或日志。判断：工作台直接看到等待超时，同轮来源片段随后仍有频控返回，超时可能先于上游错误返回而遮盖该分类；片段关联无统一request id，不能宣称严格请求级因果证实，也没有本轮DNS失败证据。私有最小收据var/message-digest-local/daily-scan-first-run.json。

本轮没有手动微信请求、重试、重启、改配置或代码。后续按现有日扫规则次日自然执行；当前没有真实文章获取或自然入箱正例，功能PR仍等本人本地验收。已有PR收件箱基础与新日扫/来源待验收缺口分开汇报，全部现有PR合入不能据此称来源恢复。

## 2026-12-02 公众号桌面轻量通道

用户明确只需公众号，不接入微信读书；同意只同步发布者、标题和公开原文链接，点击跳转微信原文。新通道不依赖WeRSS文章列表：本机已登录微信的公众号文章列表 → 受绑定身份限制的桌面助手 → 本地metadata批次接口 → 私人文章列表与增量收件箱。没有保存正文、Cookie或文章会话参数；文章身份仅由biz/mid/idx决定。此为独立实验通道，不代表WeRSS频控解除。

真实核验已在用户切换到公众号页面后完成：天津大学研究生招生的本机profile为gh_5bc7a1707fc6，文章中biz与工作台原有关注身份匹配。隔离服务http://localhost:18441的真实API初次保存1条历史文章，重复提交新增0；个人文章实际返回同一标题与公开链接1份，收件箱0符合首批基线规则。1280/375网页实际登录并核验分组、标题、原文链接、无正文及刷新后只有一份，证据位于忽略目录var/wechat-desktop-pilot。没有向原用户运行库写入实验文章。

接口POST /web-api/information-search/wechat-desktop-sources以已核验的profile、发布者和首批文章建立来源；POST /web-api/information-search/wechat-desktop-links接收绑定follow_id的后续批次。均检查当前用户、来源权限与全部文章biz；首批整批原子保存基线，即便之前存在WeRSS cursor也不把历史文发作新通知。新建桌面来源明确标记collector=desktop，不由WeRSS worker领取，也不被其他用户的同biz注册缓存误认为已注册上游。已有关注不自动改通道、不恢复暂停、不补授持续权限。

助手脚本scripts/wechat_desktop_companion.py默认不触界面、不发送；实机驱动需显式选择scripts.wechat_desktop_companion:pywinauto_driver。Windows依赖以backend的desktop-companion extra固定pywinauto0.6.9。配置和登录文件放忽略的私有目录，配置字段为workbench_origin（仅loopback）、owner_id、login_file（owner_id/cookie）、profile_username、account_name、expected_biz、boundfollow_id；初次--register-source允许尚无boundfollow_id，成功后原子写回。用户已明确允许此助手在绑定公众号列表上进行实机取链和调试。

运行示例：从仓库根目录设置PYTHONPATH为仓库绝对路径，再执行 `uv run --project backend --extra api --extra desktop-companion --frozen python scripts/wechat_desktop_companion.py --config <private-config.json> --ledger <private-ledger.json> --driver scripts.wechat_desktop_companion:pywinauto_driver --register-source --once --send`。先去掉--send试运行；--watch在北京时间12点后每天完成一轮，持久化日期、身份与去重账本。只对前台已绑定profile且用户空闲的窗口操作；日期分组只用于卡片识别，不推断发表时间。不可读文章tab选择状态时，需要本次明确核验文章tab并配置带时区article_tab_confirmed_at。

限制：当前仅扫描可见卡片（visible_subset），没有滚动补全、自动切换多个公众号、后台隐藏读取或完备历史覆盖。后续修复已加入固定发表时间门槛：只有明确晚于首次桌面基线且不晚于接收时间的文章才可通知；历史或时间不明的文章只保存链接，不因之后补时间自动补推。helper仍标注newness=unverified，因为时间来自桌面元数据，真实客户端是否提供完整时间尚未验收。自然新文、实际中午无人值守执行与端到端延迟仍待实机证据。用户正在使用键鼠或公众号页不在前台时助手顺延，不抢聊天输入。此边界尚不能当作工作台稳定自动推送的最终交付。

### 白天实机暂停与晚间接续

用户最新决定白天先验收网页，微信操作等晚上不再使用电脑时进行。未启动常驻桌面watch；最终只读核对没有desktop_driver_probe或wechat_desktop_companion运行进程，不会在白天自动点击微信。原WeRSS日扫服务与隔离网页仍保留，未因此停止或改配置。

已修复真实环境发现的窗口枚举遗漏：助手现在只从前台HWND绑定窗口，先检查WeChatAppEx进程与可见性再读取该窗口内的目标profile，不枚举其他应用文档。CLI单次失败返回非零，避免被脚本报成成功。最终root组合桌面API与助手35项及2个subtests通过。受控实机最后一次已发出卡片点击，但8秒内未确认新tab（new_tab_unknown），随后观察到原窗口不可见；未登记新文章token、未执行关闭文章步骤、未提交该轮批次，原因尚未证实。不能将其改写为取链成功或单纯归因于用户操作。

晚上继续前重新发现窗口，先只验证一张可见卡片，记录目标窗口、点击坐标、DPI与点击前后标签集合；确认真实新增文章页和恢复profile后，再整批初始基线及后续增量。若窗口不可见、身份不符或用户重新操作，停止并保留脱敏收据。已登录浏览器自动预览的脚本启动被自动审批拒绝（仅返回blocked by policy），未重复执行；现有网页截图与API验收可单独查阅。


### 网页入口复核 2026-12-02T19:56:31.793143+08:00
总控反馈18441未连通后，本机只读核验原网页PID56204仍监听127.0.0.1:18441，无需重启。实际GET http://localhost:18441/research/messages?digest=messages 为200 text/html；IP地址127.0.0.1形式为403，因ACCOUNT_PUBLIC_ORIGIN配置localhost，不能把两者混用。重新运行已有私有browser_acceptance.py，真实登录后1280/375网页检查通过，截图已刷新。正确验收入口 http://localhost:18441/research/messages?digest=messages 。未操作微信、未启动桌面助手、未改服务配置。脱敏收据var/wechat-desktop-pilot/web-availability.json。


## 无需微信实机的修复与专项交接（2026-12-02T22:18:57.510357+08:00）

固定实现组合6a578510524dcfa374f484ae2f88b38feccc2844已完成主控整合与独立审查：公众号/WeRSS/查号/缓存/持续投递/偏好/桌面助手227项和2个subtests通过；API类型一致性、TypeScript、build通过；主控最终消息页1440/375 fixture浏览器通过。后端一键关注独审60项、公开metadata修复独审92项、发表时间门槛独审50项均通过。这里的227项不等于全仓后端或远端CI通过，Windows全仓既有环境限制见前述记录。

### 本轮可确认的行为

- 新关注一次操作即可启用持续更新：FollowPanel发送enable_on_create=true；Store.add只有真正新建且来源可持续时，在同一事务内写permission并安排北京时间12点批次。已有暂停、关闭持续、旧一次性及活跃来源重复添加都保持原ID、状态、权限、due和身份；通用Store.add默认一次性语义不变，seed失败整事务回滚。后端316e9492a9、前端6a57851052。
- 公开名称/标题/链接查号与添加关注使用metadata核验，不要求正文存在，不提取正文或保存正文摘要；默认完整阅读功能保持。验证码、重定向、可信发布者、完整文章key和短链canonical一致性继续校验，且共享冷却不变。HTML仍整页下载，这不是仅下载metadata，也未解除微信频控。
- 公开metadata的长链只保留biz/mid/idx/sn，短链移除query/fragment；read_hit、响应、缓存query/body、lease和seed均使用规范链接。lookup:metadata-v1命名空间避免旧rawURL缓存重放，不手工清理真实库。对应8fbbc1f8f4+7d5cc4b001。
- 桌面新增可选published_at：固定首批baseline_at，旧receipts只迁移一次最早接收时间。历史、时间不明、同分钟不足以证明晚于基线的文章只入私人文章列表；后补时间不自动补推。未来时间整批拒绝回滚；仅明确基线后且接收前的未见文章可通知。helper只取精确publish_time完整日期时间，绝不使用正文、星期分组或当前时间补齐。对应15db65b206+7c3d3ecf。
- 已投递且已读旧文主动搜索仍返回的API对照已持久化为test_wechat_provider_cache.py回归（a182a00429）；原有12点、同号合并、不同来源串行、跨天去重和限流保留状态继续通过。

### 实际网页加载

18项隔离pilot SQLite通过SQLite backup保存后，仅停止经祖先链确认的18441网页进程，重新加载本机6a57851052代码和最终build。原18180网页、18081来源、原worker与微信授权未处理；没有启动桌面watch或操作微信。22:16实际GET localhost页面200，/openapi.json包含published_at，127.0.0.1形式仍403。重新实际登录的1280/375页面核验通过，既有真实TJU标题/规范链接仍一份。证据var/wechat-desktop-pilot/offline-fixes-loaded.json、browser-acceptance.json及pre-offline-fixes-backup.json。入口仅本机http://localhost:18441/research/messages?digest=messages，不是公网验收地址。

此前GitHub直连超时；本轮再次正常推送成功，远端任务分支已同步至6a57851052。未新建功能PR，未合main、未生产部署。文档补交随后另记。

### 四类待办与主控裁决

1. 需要管理员处理：本轮无新增Issue。未把本机网络超时或尚未证明的搜索配置问题转成服务器管理员故障。
2. 需要合入的PR：本轮功能仍在codex/message-digest-open-sources，按本人本地验收后再新提PR；现有PR全部合入不会自动带入本轮尚未提PR代码，也不能代替真实来源验收。最新main/CI/冲突在正式提PR前重新核对，不复用旧基线绿灯。
3. 需要本人协助登录或测试：仍遵守本人明确交机后才恢复公众号单卡实机；本轮不新增催办或扫码要求。网页预览与离线代码可单独验收。
4. 需要继续探索或开发：真实稳定文章供给、自然新文入箱/日扫/延迟和桌面窗口生命周期仍未通过。桌面只覆盖前台可见文章且依赖本机微信；完整多公众号覆盖和服务端无人值守能力尚缺。普通公开检索/WeRSS仍主要按未见文章键判断增量，未在所有来源统一发表时间门槛。

另交主控产品裁决而非向本人逐项追问：学校/学院都是自由input，已无学校名单select，但新用户仍被前后端限制至少3组且学院必填，不能只保存一所学校。是否改1–7组/支持仅学校需纳入后续范围。provider主入口本身支持名称、标题和链接自动识别；配置存在但不可用时不能切到公开核验备用表单，这属于备用入口可达性改进，不能绕共享冷却。公开名称/标题检索还依赖适用DeepSeek搜索配置；MODEL_NOT_CONFIGURED与WERSS_NOT_CONFIGURED是不同外部状态，不能说没有标题代码或保证全微信账号完整覆盖。输入覆盖审计原件位于wechat-desktop-companion/ponyfish/var/requirements-audit.md。


## 单校消息来源交付（2026-12-02T23:34:17.065805+08:00）

按总控明确裁决，仅调整消息订阅来源：允许从1所学校开始，学院可不填；保留1–7组、已有多组数据、学校必填和其他模块契约。FollowingPanel仅被消息速递和公告订阅页复用；FollowTarget只属于official_notices.following及官方/微信邀请转关注，未改学生档案、申请或通用Criteria。

固定实现为UI16b522fba971fa2892893bc92aded648411621d8、backend a766f81419988c6c4fe393a1fe472b6e78cd36b8，自动生成类型e6409ff9d934a0209f16c457ca3144472b2f3bdb。新页面初始一行，学校即可保存及查找官网，学院为空不显示多余分隔符；已有3/7组保存刷新、3→1缩减保持ID/字段，revision冲突、owner隔离、上限、重复源和官方URL校验继续保留。新学校单独查询的Criteria仍包含指定学校，不会变成无学校检索。

一并修复已确认的消息缓存归属缺口：原快路径只核学院，空学院或跨校同名学院可能直接附上其他学校通知。现只在_follow消息任务的缓存复用增加学校校验，采用原新提取路径相同学校匹配规则；不匹配走原提取/归属核验，匹配学校仍零额外模型调用。没有更改其他业务的学校名规则或契约。

最终e640组合294项后端及2个subtests通过，包含公众号、WeRSS、消息关注、官网阅读/发现、学校来源和邀请；独立完整差异审查52项通过、无P1/P2。API一致性、TypeScript、build通过，主控最终1440/375消息页fixture浏览器BROWSER_PASS；作者也在新schema下完成API/TS/build。所有保存/刷新/缓存负例均使用临时库和fake模型，不是真实官网检索验收，也不代表全仓CI通过。

18项pilot SQLite一致备份后，仅重新加载18441隔离网页，未改原18180/18081/worker或微信会话。23:32实际页面200，OpenAPI school为必填、department可省略且default为空字符串；真实TJU文章网页1280/375仍通过。运行源码e640（后续文档提交不改变源码），入口http://localhost:18441/research/messages?digest=messages，收据var/wechat-desktop-pilot/school-only-loaded.json、school-only-backup.json和final-school-source-*日志。没有进行微信桌面操作。

四类待办：管理员本轮无；功能PR继续等本人本地验收后新提，未合main/未部署生产；本人协助本轮不新增，仅继续等本人明确交机才恢复微信实机；后续仍需稳定公众号真实供给、自然入箱/日扫/延迟及桌面窗口生命周期和完整覆盖验证。本次单校/可选学院缺口已解决，不再列待裁决；公开备用入口及全通道发表时间策略仍沿既有专项交接。


## 2026-12-03 真实单篇取链与隔离入库验收（2026-12-03T01:11:07.795463+08:00）

本轮已通过read_thread核实本人在总控聊天明确“现在开始可以操作微信了”及今晚允许使用computer use，root为唯一桌面操作者。源码固定594dbdc937112b2b067889f80eb439e628da036c，无源码修改。仅进入公众号页面，恢复已绑定的天津大学研究生招生profile与文章tab；不处理私人聊天，不点击微信内关注或发送消息。

北京时间00:15:29–00:15:32，现有pywinauto助手实机自动打开第一张卡片、取得标题和四字段规范原文链接、关闭自己新增的文章tab并返回原profile。restored=true，操作前后tab runtime集合完全一致，DPI awareness=2。只保存标题及公开biz/mid/idx/sn，没有保存正文或会话参数。此前new_tab_unknown未在本次单卡重现，不能据此断言其旧根因已查明。证据var/wechat-desktop-pilot/one-card-live-receipt.json及one-card-live-metadata.json。

随后将该次实际捕获的metadata登记到专用隔离试验账号（不是本人正式账号）：首次evidence_added=1、baseline_established=true、inbox_added=0；重复登记相同follow ID且evidence/inbox均0新增。API私人文章匹配1份；对该专用账号实际登录网页的1280/375分组、标题、规范href、无正文及刷新后只有一份均通过。证据single-card-api-acceptance.json、single-card-browser-acceptance.json和single-card-browser-*截图。该篇此前已观察到，不是新发表样本；可以称“单篇真实自动取链并登记个人文章通过”，不能称“自然新文入消息箱通过”。

时间头检查与有限批次尚未完成：第一篇published_at缺失；后续时间头探针在设置焦点/移动鼠标阶段报RuntimeError，堆栈落pywinauto/mouse.py:62，该分支为No active desktop。只读检查当前InputDesktop实际为Screen-saver（最终00:59复核仍如此）；这不等于已经证明Windows锁定，但活动输入桌面不可用。没有尝试解锁、退出安全桌面、更改系统安全/屏保设置或绕过限制。停止全部微信输入，最终没有one-card/header/companion进程或常驻watch。原18180/18081/worker没有重启，也没有手工刷新WeRSS受限接口。

额外诊断证据desktop-interaction-state.json、publication-header-live.json。独立Agent只读四份非敏感收据核实单卡/还原/metadata/基线与去重结论，未读取凭据或数据库；其指出Screen-saver需单独诊断收据，现已补齐。原始地址、Cookie和登录文件仍只在忽略目录，本轮不提交真实采集数据。

四类待办：管理员本轮无新增Issue；功能PR仍按本人本地验收后再提，本轮仅保存实机验收记录；本人协助无需此时催办，后续恢复可交互桌面并交机后才能继续；继续验证先查一篇的publish_time实际可用格式，再做连续两篇小批次及去重，最后以真正基线之后的新文章和自然日扫核验消息箱新增/不重推及延迟。单卡成功不解决桌面依赖、完整多号覆盖或服务端无人值守，全部现有PR合入也不能替代这些实机缺口。

## 2026-12-03 最新消息与公众号动态

本地 18441 已载入两个展示区。院校页 /notices 的“最新消息”按本人账号和北京当天发现时间取关注公告，顶部管理保留学校设置、官网检索和公告订阅。公众号页 /research/messages?digest=messages 的“公众号动态”按来源展示本人最近收录的最多50篇文章，收录日期和原文可点链接分列。摘要和列表共用同一批条目，本轮发送标题和来源给已有模型，使用当前用户、频道和条目版本缓存成功结果。失败可重试，原文列表持续可读。日期、内容及失败均区分真实和样例，不将基线旧文计入当天新推送。

后端回归覆盖北京时间边界、账号隔离、本地旧文章、去重、空态、失败重试和缓存。1280/375 浏览器实测本人专用验收账号的真实历史公众号文章和真实模型摘要；院校当天没有真实投递，使用隔离浏览器请求替身复核有数据、模型失败、重试与正常原文链接。截图和验收脚本在 var/wechat-desktop-pilot/latest-*、check_latest_ui.py、check_latest_wechat.py。尚未提 PR。

## 定时关注与导入反馈

本地“管理关注”可进入独立的定时关注面板，四个渠道共享本人学校学院范围，各自配置关键词、间隔和开关。每组首次扫描建立基线，之后的新命中显示在该渠道最近推送。18441 自带仅处理此本地库的分钟调度。公众号日常扫描继续使用既有每日12点机制。浏览器 1280/375 检查了规则保存、刷新回读和原样恢复；实际公开网页样本完成搜索并建立基线，尚无基线之后新增推送的自然现场证据。其他渠道受既有账号授权及搜索服务条件约束。

微信手工导入按实际处理结果反馈。旧版官网、消息列表、公告查找与详情、本地来源草稿四套浏览器回归已调整到对应普通页与管理入口，两个宽度均通过。公告详情保留日期、过期提示及“查看官网原文”，已移除所有公告共用的泛化免责声明。

### 18441 本人公众号到期与收件（2026-12-03）

18441 的启动器为此实例的消息库和账号库同时消费关键词定时与公众号每日批次。微信公众号桌面来源按北京时间12点到期后显示等待本人桌面助手；收到匹配账号、关注及发布者的真实回执后更新下次到期。网页服务不启动微信桌面操作。绑定时使用各自本地工作台账号登录，校验本人和启用的关注。默认网页验收账号使用 scripts/bind_wechat_desktop_pilot.py --account web；昨晚的单篇实机账号使用 --account companion --follow-id 对应原ID。生成的配置位于忽略目录 var/wechat-desktop-pilot/bound-companions 下，各owner与follow使用各自的配置、授权和独立进度文件。

两账号的个人文章、收件和跟进结果分别核查。昨晚单篇的同owner、同follow、同标题和规范链接已经读回，个人文章1份，真实公开阅读本次返回需要验证。同一真实文章重放在临时库得到基线1、重复0、推送0；两天增量验证使用受控UI和时间，已证明值班扫描、正式API、受绑定的同账号助手、基线、新文推送和重跑去重。正式用户新文章和自然推送仍待现场，进展收据见私有目录 noon-last-night-owner.json。12月2日18180的refresh超时、同轮上游200013属于另一实例，不能当作18441的扫描结果或归因。


## 小红书点点每日推送

在消息速递顶部「管理关注 → 管理定时关注」选择“小红书点点”，沿用本人的学校与学院，填写关键词后启用。默认每天检查，首次建立基线；后续首次匹配的可读引用出现在「公众号与消息」页的小红书点点分组。点击标题打开实际来源。普通“小红书”仍使用独立检索通道。

运行每日调度的进程需设置 `XHS_DIANDIAN_ENABLED=1`，并有项目 Playwright Chromium 运行时。默认隔离目录为工作台数据目录中的 `diandian-profiles/<sha256(owner)>`，可用 `XHS_DIANDIAN_PROFILE_ROOT` 更换根目录。`XHS_SESSION_ROOT` 如已提供同一用户的受权采集器登录文件，可用于该用户的无头浏览器授权初始化。后台最多并行三个点点规则，每个任务最多等待240秒。只给了远程采集器 socket、没有同账号可用本地授权时，规则保留待授权，前端显示下次检查状态。

收据位于当前工作树 `var/wechat-desktop-pilot/diandian-daily-replay.json` 和 `var/diandian-same-owner-pilot/live-receipt.json`。历史授权来源回放首轮零、次日两篇、重扫仍两篇，桌面和手机宽度已检查。2026-12-03 原18226试点同一用户的新无头现场测试被点点页面提示网络受限，基线与实际推送均为零。
