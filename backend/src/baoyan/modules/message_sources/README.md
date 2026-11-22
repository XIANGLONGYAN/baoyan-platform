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
