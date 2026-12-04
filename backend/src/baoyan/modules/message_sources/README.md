# 微信消息订阅与历史提醒

消息速递的官网页展示北京时间当天记录的公告。公众号页按收录或投递时间展示本人最近的公众号文章和已有点点消息，最多 50 条，链接指向原文。两页使用已有标题和来源生成概览，摘要暂时无法生成时仍可浏览列表。没有记录时显示空状态。

`GET /web-api/information-messages/latest?channel=official|wechat` 返回列表和内容版本。用相同的渠道和版本请求 `POST /web-api/information-messages/latest/summary` 获取概览。工作台按用户、渠道、日期和内容版本复用已生成的摘要。关注管理、原消息记录与公告搜索仍可从“管理关注”打开。

在 backend 目录执行 `uv sync --frozen --extra message-sources`。网页与 stdio 共用 BAOYAN_MESSAGE_DB 指向的私有 SQLite 文件。可信宿主启动 `uv run --no-sync python -m baoyan.modules.message_sources.server` 时按当前账号设置 BAOYAN_MESSAGE_USER。

消息速递支持微信关键词订阅、文本与文章导入、历史收件箱和已读。QQ 群事件、绑定、监控、消息访问及搜索已退役。原 SQLite 文件、历史群消息、授权和收藏记录保留。旧群消息和相关原文入口不再提供内容。

部署退役版本后，可以停用独立部署的旧 QQ 接收进程，撤销腾讯开放平台的旧回调，并移除服务私有配置中的旧 BAOYAN_QQ_* 变量。继续保留消息数据库和微信配置。

### 微信转入与来源标记

工作台手工转入可以单独附上公众号链接。链接通过格式验证，文本导入不访问该链接。提醒区分用户转入文本和已读取的公众号文章。手工文本及链接作为一组去重，公众号直读仍按文章 URL 去重。原有提醒继续可读。

### 公众号主动检索

在关注与消息页提交关键词，工作台会通过 DeepSeek 公开搜索取得最多六条微信候选并读取原文。登录接口为 `POST /web-api/information-messages/wechat/search`，请求体为 `{"query":"天津大学 推免"}`。该操作独立于关键词订阅，结果留在本次页面。验证页保留原文链接，供用户自行打开。

高校账号按平台原文身份信息核对。预设名单的依据来自[天津大学研招办](https://yzb.tju.edu.cn/xwzx/zxxx/202310/t20231009_323410.htm)、[上海交大机械与动力工程学院](https://me.sjtu.edu.cn/YanJS/mainnotice/7569.html)和[上海交大医学院研招联系方式](https://yzb.sjtu.edu.cn/contact)。管理员可用 `BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS` 配置经核验的账号 biz 到高校证明网址的 JSON 映射，用 `BAOYAN_WECHAT_SELECTED_IDS` 配置精选资讯号的 biz 数组。精选名单默认空。身份缺失或冲突的候选留在待核组。
