# 微信与 QQ 消息订阅

在 backend 目录执行 `uv sync --frozen --extra message-sources`。两个入口共用 BAOYAN_MESSAGE_DB 指向的私有 SQLite 文件，以及 BAOYAN_QQ_GROUPS 中按用户配置的群 openid 列表，例如 `{"demo":["sandbox-group"]}`。目录须存在且仅服务账号可访问。

- MCP 客户端以 stdio 启动 `uv run --no-sync python -m baoyan.modules.message_sources.server`，由可信宿主为每个账号单独设置 BAOYAN_MESSAGE_USER。调用 list_sources 后用 set_subscription 选择来源和关键词。微信支持提交公众号文章链接或用户转入的文本。文章返回截止时间相关原句，供用户核对。
- 工作台自带 POST /qq/events，使用和消息页相同的数据库。需要单独运行接收端时用 `uv run --no-sync uvicorn baoyan.modules.message_sources.qq:app` 启动。设置 BAOYAN_QQ_APP_ID 和 BAOYAN_QQ_SECRET，在 QQ 开放平台配置转发到 /qq/events 的 HTTPS 回调并订阅 GROUP_AT_MESSAGE_CREATE。使用机器人已加入的获准测试群。
- 普通群消息默认为关闭。应用获准接收全量群消息且群内开启接收后，在 QQ 开放平台订阅 `GROUP_MESSAGE_CREATE`，在 QQ 回调服务设置 `BAOYAN_QQ_FULL_MESSAGE_GROUPS` 为启用群 OpenID 的 JSON 数组，例如 `["sandbox-group"]`。工作台用户仍须有该群授权，并在消息页建立自己的关键词订阅。两种事件沿用相同的签名校验和消息 ID 去重，未匹配的消息不入库。
- 匹配后立即写入收件箱。管理员后续可用 list_alerts(after_id) 增量读取并展示提醒。订阅关键词采取全部命中，同一用户、来源、事件只产生一次提醒。微信来源的文章与手动导入仅匹配提交者。

运行测试：`uv run --extra message-sources pytest tests/test_message_sources.py`。上线前用平台沙箱与真实文章核验。

## 工作台网页接入

在消息页选择一个获准的 QQ 群，先保存关键词，再开启「监控此 QQ 群」。新建网页订阅默认暂停，既有订阅维持已有状态。暂停只停止当前账号此群的后续关键词匹配，保留关键词及历史提醒。关键词匹配无需模型。真实群消息仍需配置测试机器人及 HTTPS 回调。

`/research/messages`提供本人关键词订阅、微信文本/文章主动导入、个人收件箱与首次已读。页面同时复用已有院校关注feed和平台通知接口，按时间汇总最近结果；院校最近50条、平台最近20条，微信QQ每20条分页，完整公告及平台记录仍从原页面查看。平台通知发布权限不变，本页不提供新发布权限。

新增`/web-api/information-messages`：sources、subscriptions PUT/DELETE、imports/text、imports/article、alerts分页和alerts/{id}/read。用户编号只能来自现有Cookie认证，不接受请求中的owner；不改变`BAOYAN_MESSAGE_USER`。独立stdio原工具仍可使用，原数据库表与事件去重语义保留，仅增量增加alert_reads。

网页默认使用`XHS_APP_DATA_DIR/message-sources.sqlite3`，私有0700目录/0600文件；显式设置`BAOYAN_MESSAGE_DB`时与独立MCP/QQ回调共享该库。可信宿主的`BAOYAN_MESSAGE_USER`与`BAOYAN_QQ_GROUPS`键须使用对应工作台用户UUID才能共享其网页记录；旧别名记录不会自动转给任意网页登录者。撤销群授权后，后端列表和已读接口同时隐藏该群历史，原始记录保留。停止订阅只停止之后的匹配，重新启用不自动扫描历史。

公众号文章读取限定HTTPS的mp.weixin.qq.com文章路径，不跟重定向，4MB响应/20万字正文上限。解析不可用、访问限制或失败时改用主动转入文本；原文中的截止句仅供核对，不生成确定日历日期。先保存订阅，全部关键词命中且事件首次出现时才入本人收件箱，未匹配的导入仅返回本次预览，不声称已经长期归档。

文章解析继续使用PR40已有message-sources依赖。发布打包将其与api/model一并导出；QQ 回调由工作台网页进程直接处理。管理员在网页服务的私有配置中设置应用凭据和获准群，在 QQ 后台填写工作台域名下的 /qq/events 并选择所需事件。缺少凭据时接口返回 503。当前不读取任意群的完整历史，不自动监测公众号，不自动向群、邮箱或飞书发送消息。

新增`test_information_messages.py`验证Cookie身份、全关键词匹配、重复导入、分页、持久已读、群授权撤销及跨用户；原`test_message_sources.py`继续验证stdio和签名事件。合成网页验收和真实平台联调分别记录。

### 微信转入与来源标记

工作台手工转入可以单独附上公众号链接。链接通过格式验证，文本导入不访问该链接。提醒区分用户转入文本和已读取的公众号文章。手工文本及链接作为一组去重，公众号直读仍按文章 URL 去重。原有提醒继续可读。

### 公众号主动检索

在关注与消息页提交关键词，工作台会通过 DeepSeek 公开搜索取得最多六条微信候选并读取原文。登录接口为 `POST /web-api/information-messages/wechat/search`，请求体为 `{"query":"天津大学 推免"}`。该操作独立于关键词订阅，结果留在本次页面。验证页保留原文链接，供用户自行打开。

高校账号按平台原文身份信息核对。预设名单的依据来自[天津大学研招办](https://yzb.tju.edu.cn/xwzx/zxxx/202310/t20231009_323410.htm)、[上海交大机械与动力工程学院](https://me.sjtu.edu.cn/YanJS/mainnotice/7569.html)和[上海交大医学院研招联系方式](https://yzb.sjtu.edu.cn/contact)。管理员可用 `BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS` 配置经核验的账号 biz 到高校证明网址的 JSON 映射，用 `BAOYAN_WECHAT_SELECTED_IDS` 配置精选资讯号的 biz 数组。精选名单默认空。身份缺失或冲突的候选留在待核组。

## QQ 团队机器人试点绑定

运营者在 QQ 开放平台审核并配置团队机器人，平台侧将试点群限制在获准范围。部署时在工作台服务的私有配置中设置下列项，工作台与可选的独立回调使用同一个 `BAOYAN_MESSAGE_DB`。真实凭据、群 OpenID 和本地数据库均保留于私有配置。

| 配置 | 用途 |
| --- | --- |
| `BAOYAN_QQ_APP_ID`、`BAOYAN_QQ_SECRET` | 同一个团队机器人应用的服务器凭据。腾讯后台回调配置为工作台的 HTTPS `/qq/events`。 |
| `BAOYAN_QQ_PILOT_GROUPS` | 获准试点群 OpenID 到页面标签的 JSON 对象。标签对登录用户可见。 |
| `BAOYAN_QQ_BOT_CARD_URL` | 腾讯团队机器人资料卡 HTTPS 链接。使用 `qun.qq.com`、`qm.qq.com`、`q.qq.com` 或 `bot.q.qq.com` 的官方主机。 |
| 腾讯回调订阅 | 开启 `GROUP_AT_MESSAGE_CREATE`、`GROUP_ADD_ROBOT`、`GROUP_DEL_ROBOT`。试点默认采用 @ 模式。 |
| `BAOYAN_QQ_FULL_MESSAGE_GROUPS` | 可选且独立的运营者配置。新增绑定不会更改平台群消息范围或此变量。 |

最短使用路径是登录工作台，进入「关注与消息 → QQ 群连接」，打开资料卡，由自己有权限的群主或管理员把机器人添加到对应试点群。点击「生成绑定指令」，用群主或管理员的 QQ 在该群 @ 机器人并粘贴指令。确认显示已绑定后，可生成连接测试指令，以刚绑定的同一个 QQ 账号发送，成功时网页显示最近测试收件时间，然后设置收件关键词。

绑定指令和测试指令 10 分钟有效，只能使用一次。签名事件必须提供 `author.member_role` 和 `author.member_openid`。当应用回调没有成员角色时，网页显示角色待核查，联系运营者检查平台配置。官方独立成员详情 API 当前内邀，本实现未调用。测试指令只更新时间，普通通知继续按关键词写入收件箱。

暂停时隐藏该群历史并停止接收，恢复后继续使用原关键词。解绑撤销权限并取消该群关键词。签名退群事件立即撤销该群各账号绑定及挑战，清除订阅并隐藏历史；重新加群事件也需要重新绑定。试点群由绑定管理，旧 `BAOYAN_QQ_GROUPS` 仍适用未纳入试点且未退群的旧群。已经通过管理员签名绑定或收到退群事件的群永久停止通过旧环境变量授予访问，重新接入需走试点绑定。

上线验收使用获准群，分别观察腾讯挑战、真实管理员绑定、本人测试时间、群 @ 通知入箱、匿名或其他账号隔离和退群撤销。合成回调专项与真实腾讯沙箱验收分别记录。 [群 @ 回调](https://bot.q.qq.com/wiki/develop/api-v2/autogen/event/group_at_message_create.html) · [加群事件](https://bot.q.qq.com/wiki/develop/api-v2/autogen/event/group_add_robot.html) · [离群事件](https://bot.q.qq.com/wiki/develop/api-v2/autogen/event/group_del_robot.html) · [成员详情权限](https://bot.q.qq.com/wiki/develop/api-v2/autogen/api/v2_groups_group_openid_members_member_openid.get.html)

### 工作台账号连接

从顶栏「账号连接」打开私人身份绑定页。QQ 互联网站应用使用 BAOYAN_QQ_CONNECT_APP_ID 和 BAOYAN_QQ_CONNECT_APP_SECRET；微信开放平台网站应用使用 BAOYAN_WECHAT_OPEN_APP_ID 和 BAOYAN_WECHAT_OPEN_APP_SECRET。管理员需为各自网站应用登记 HTTPS 的 ACCOUNT_PUBLIC_ORIGIN，并核准对应回调路径 /connect-source/qq 或 /connect-source/wechat。机器人资料卡与网站应用分别配置。

用户在平台官方窗口确认后，工作台用一次性 state 核对发起人、平台和应用，通过服务端交换验证平台身份。数据库保留应用范围内的身份摘要和工作台账号关联。未配置网站凭据时展示待配置。新添群需要相应群授权；个人微信网站授权仅验证身份，公众号文章来自已接入的公开来源。[QQ 互联授权码说明](https://wiki.connect.qq.com/使用authorization_code获取access_token/) · [微信网站应用登录指南](https://developers.weixin.qq.com/doc/oplatform/Website_App/WeChat_Login/Wechat_Login.html)
## 按群号申请与个人规则

在消息页选择「＋ 添加群聊」。输入的普通群号先保存为本人申请。运营方核实普通群号、群名和应用的群 OpenID 后，将映射写入私有配置 BAOYAN_QQ_VERIFIED_GROUP_NUMBERS（普通群号到 OpenID 的 JSON 对象），OpenID 也须已在 BAOYAN_QQ_PILOT_GROUPS 的名单内。对应群主或管理员在该群 @ 机器人，发送工作台生成的 10 分钟一次性指令完成授权。普通群号、机器人资料卡扫码、测试指令、群名都不能单独授予收件权限。回调缺少管理员角色时，界面提示核查平台权限。

解绑按已授权的群 OpenID 生效。即使群号映射配置损坏，用户仍可解绑，停止收件并撤销历史消息访问；解绑前签发的指令不能重新授权该群。机器人退群也会使此前签发的接入指令对该群失效，即使当时群号映射无法读取。重新入群后用新指令接入，其他群的指令继续有效。升级前签发且尚未使用的接入指令需要重新生成，已建立的授权继续有效。

新申请确认后启用默认规则；已有关键词订阅保留原词与暂停状态。可按群自定义任一关注词、排除词和优先院校。对命中优先院校的未读提醒优先展示；提问及未匹配消息不进入个人收件箱。添加第二群不改变首群的设置。普通消息接收范围需要运营方在平台和该群配置权限；每个工作台账号实际收到匹配规则的经签名、无 @ 的群通知后才显示验证完成。离群、解绑会清除相应验证。真实联调需平台与获准群提供测试消息。[腾讯 QQ 机器人文档](https://bot.q.qq.com/wiki/develop/api-v2/)
