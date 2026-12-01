# 微信来源与消息速递主线整合

核查日期：2026-12-02。核心候选 a1313e01cb4d1e46fc7aaeeea4d38d74a4e87a34，普通合并双亲为消息速递3f00679821d1e7de0a35762cef63c3b49adc253e与main c202b3af11874cc369f3a8b97377a1ef923893b6。工作树C:/Users/13910/.codex/worktrees/werss-cooldown-review/ponyfish。本批未改来源运行树、重启服务、请求微信或提交远端。

## 最终行为

- main已有公众号名称、文章标题、原文链接查询与平台连接入口保留。消息速递在WeRSS未配置时复用该公开查询面板；配置后提供来源查号、候选确认和按发布者分组的文章列表。
- 新provider候选按钮明确为“关注并接收更新”，本人确认成功时同一数据库事务写关注和持续授权。重复确认复用本人记录。原main一次性关注升级仅补provider字段，保留原身份条件、基线、启停状态和权限；不会隐式转成持续授权。
- 从旧消息速递库升级时，旧active provider记录来自原确认流程的显式更新授权，仅一次迁移承接；旧main一次性记录、暂停记录不在承接集合。迁移标记持久化，撤权/重开不重授予。迟到旧lease不能写回。
- 首轮真实返回已有文章时：写follow_evidence；个人文章接口读取时同步到personal_wechat_articles，因此分组feed可见历史文章并计入未读。持续投递同轮只建立cursor，wechat_inbox为0，不制造历史新消息。下一轮首次发现新稳定键，feed增加文章，wechat_inbox写一次；重跑不重复，已读重开保留。
- 升级后的原main一次性记录，只有本人随后明确开启持续更新，才沿上述基线和增量流程；保留publisher_id不会导致持续任务被误作one_check完成而停止。
- source共享WeRSS冷却、准确的200013/40402/网络阶段错误、缓存读取和Windows worker互斥保留。其他公开来源在冷却时仍可运行。
- 旧#source-follows直链继续打开管理弹窗；普通新消息页仍使用顶部管理入口。

## 代码整合与验证

实际解决follow_runner.py、follows.py、WechatSearch.tsx及api.generated.ts四处冲突。后端同时保留provider与main主题/稳定发布者分派，持久授权/首轮基线/去重/账号隔离，类型从组合后的实际API重新生成。新增provider组合授权、旧库迁移后撤权重开、迟到lease拒绝和旧一次性升级后持续两轮测试。新消息速递浏览器加入现有CI，并按操作系统使用已配置Chrome或Playwright Chromium。

已验证：110项微信投递/偏好/邀请/检索/WeRSS专项通过；追加旧main升级后持续两轮对照后最终22项WeRSS测试通过；已有Windows跨进程worker锁测试1项通过；前端状态测试2项通过；API一致性、TypeScript和生产构建通过。显式PYTHONPATH和import.__file__核对均指向候选工作树。

正式构建+认证Cookie API+SQLite受控WeRSS浏览器1280/375通过，平台连接受控浏览器1440/375通过。截图：[桌面](../frontend-review/message-digest-integration/desktop.png)、[窄屏](../frontend-review/message-digest-integration/mobile.png)。截图是合成来源，未使用真实微信内容或私人会话。

核心候选与固定main的merge-tree预演退出码0，完整main三点差异28文件已检查。主线旧微信邀请浏览器用例的旧搜索区定位需要迁移到新UI，主控已安排独立测试分支；发现的旧直链功能回归已在核心候选修复。该用例适配及组合复验完成前，不把全部浏览器CI记为通过。

## 真实来源边界

本批只能证明组合实现和受控流程。源服务真实文章仍为0，不能用本批基线、fixture文章或合并成功替代真实新文入箱验收。source真实DNS故障与微信限流的后续恢复、手机扫码和未来新发布自然投递仍由主控和来源负责人接续验证。管理员仅负责PR合入及服务器相关操作；其他验证由本模块继续负责。

## 顶部管理持续授权补证

旧main一次性关注升级provider后，顶部管理弹窗现在通过既有PATCH recurring:true提供“启用持续更新”；已授权来源不重复显示授权按钮。未配置provider时仅渲染完整FollowPanel，避免同一来源重复管理控件。原main稳定文章键在provider record前按已有可信唯一映射规范化，同文tuple/短链不重复投递；无唯一映射时不按标题或名称猜测。原文章ID、已读与评分保留。

本轮49项相关后端测试通过；生产构建、API一致性、typecheck与1280/375浏览器通过。浏览器从普通顶部管理入口覆盖provider=true旧一次性来源→明确授权→首轮旧文inbox0→后续新文只一次，并实际切换provider=false验证授权控件仅一份。另将主控ad188所含独立QA wechat_invitation_browser.py脚本只读加载到本候选执行，1440/375通过；未修改该QA文件，账号切换及延迟确认隔离、跨页面已读与评分保留均通过。

持续授权受控截图：[桌面](../frontend-review/message-digest-integration/legacy-consent-desktop.png)、[窄屏](../frontend-review/message-digest-integration/legacy-consent-mobile.png)。全部使用合成来源与隔离SQLite；上述通过不代表真实微信文章已入箱。
