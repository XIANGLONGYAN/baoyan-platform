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


## 消息速递主控最终本地整合（2026-12-02）

复核175cf71候选时独立复现provider短链补全tuple后个人文章与inbox已读不同步，以及确认入口越过共享冷却/重复登记上游。隔离修复提交873d9ec2cd2ecbd607fb320a8851421dba63fb6d补齐跨表身份迁移并保留原ID、已读与评分；确认在短事务内检查既有来源、共享冷却及容量，HTTP在全库写锁之外执行，使用同来源登记预约与提交前复查。另修复慢请求期间取消旧关注被迟到结果重新创建的问题。主要回归先失败后修复，独立89项组合通过。

主控从3f006快进到固定873d9ec2，在实际验收工作树复跑98项微信/WeRSS/偏好/邀请/关注/部署补丁/授权迁移/缓存故障回归通过；API一致性、TypeScript、构建和2项状态测试通过。消息速递1280/375、旧微信邀请1440/375、平台连接1440/375浏览器检查均通过。浏览器使用独立临时SQLite和模拟上游，不写真实验收库。

仅停止本机消息速递自己的stack后，用SQLite backup API一致备份18个数据库及10项私有状态文件，位于忽略的var/message-digest-local/pre-main-integration-20261202。快进并构建后重新启动网页/worker/WeRSS；本机登录与关注列表HTTP200。比对确认原关注ID/owner/target/启用状态不变，证据数0->0，旧明确持续关注迁移权限1条，账号及微信授权文件哈希不变。微信读书pilot18239保持原PID57592，本轮没有触碰扩展实际加载目录。

当前仍WERSS_RATE_LIMITED、0篇真实文章，没有为本次整合手动刷新微信。备份、fixture和功能合并不能代替真实文章入箱与自然推送验收，未提交正式功能PR。下一步分别跟进自然检查固定阶段日志和由平台连接主控承接的微信读书真实来源验证。


## 2026-12-02 11:53 日扫版最终固定交接（供平台连接主控独立整合）

本节取代旧文末微信读书待扫码/待验证安排：用户已取消微信读书，仅微信公众号。私有试验目录和知乎扩展保留。平台连接主控报告PR174 head c8247550/base54381eaf含新版PlatformConnections、PersonalLogin与XHS修复；这些远端状态为来源报告，本聊天不覆盖其文件、不重推该PR。

- 消息速递最终功能代码SHA：dd1a3a66a190148cb907fdb0587ca4eeaea98ef2；完整本地验收文档提交：c97026c984（其parent为dd）。分支codex/message-digest-open-sources。11:53核验时工作树干净，未推送/未提交新功能PR。
- 已读身份与冷却确认入口修复：873d9ec2cd2ecbd607fb320a8851421dba63fb6d。若整合方仍停175cf71，必须保留该提交；若已有5f4875b24e，则日扫增量在5f之后。本轮源码差异范围175cf71..c970不含PlatformConnections、PersonalLogin或XHS采集器文件，不能用旧快照整文件覆盖新主线页面。整合到新main仍需独立解决实际冲突并完整复验，不复用旧head的CI结论。
- 日扫增量提交链（按顺序）：ae348f33关闭添加即历史抓取；f3d155d879日批次；47ac937bea租约与账号状态；4b66c3956b冷却/次日due分离；39dc7f51测试迁移；54d6c4e9ac私有搜索缓存；5315cd8d1d日扫状态与浏览器fixture；5e13b80b邀请/共享失败测试；eaf80880ce原文关注与搜索频控持久化；bb370cce页面规则说明；dd1a3a66a1下次检查与上海中午对齐；c97026c984加载文档。它们是本树cherry-pick后的实际SHA，不是实施Agent隔离树的原SHA。
- 行为：北京时间每日12:00开始，每五分钟领取一个稳定公众号来源，部署内全局串行、同来源跨用户一次获取再按授权分发；每日批次持久化，晚启动仅补当天；忙/冷却顺延，真正尝试失败当天不自动重抓。初次历史只建基线，后续新文按本人去重入箱，旧ID/已读/评分保留。
- 搜索按owner/操作/查询/来源配置缓存一小时，保留已推送结果；冷却miss先于模型与来源拦截，相同查询并发用900秒租约。provider发现每个HTTP前检查冷却；原文关注读取也先guard。共享冷却一小时独立于日扫due，反复操作不延期；人工全文导入及独立经验搜集公共阅读路径不冒称均被WeRSS冷却覆盖。
- 固定dd实际源码147项后端回归通过（test_werss/test_werss_patch/test_werss_permission_migration/test_werss_limit_cache_failure/test_wechat_delivery/test_wechat_preferences/test_wechat_invites/test_information_search_follows/test_wechat_daily/test_wechat_provider_cache/test_wechat_search）。每日策略11项。API一致性/TS/build、状态3项通过。最终dd消息速递1280/375和旧邀请1440/375通过；平台连接1440/375此前本轮eaf组合通过，PR174新版由平台连接主控另验。样本均fixture，不是真实微信文章。
- 11:10已加载dd代码，18SQLite/10私有文件备份var/message-digest-local/pre-daily-scan-20261202；本地登录204、关注200。来源安全配置实际GET确认max_page=0、gather.model=web、gather.content=False、gather.content_auto_check=False、server.enable_job=False；账号/微信授权/AKSK文件哈希不变，worker.lock由运行进程正常占用。加载收据var/message-digest-local/daily-scan-loaded.json。
- 11:53 mode=ro复核：follow_evidence/personal_wechat_articles/wechat_inbox/wechat_delivery_cursors仍全0；最近自然检查10:38:01 WERSS_RATE_LIMITED。12点尚未到，没有今日批次，不为此次回报手动请求微信。11:44只读曾确认本地共享冷却计时结束，仅代表本地计时，不代表上游解除风控。
- 已有PR路径：收件箱基础已在组合里验证，不能用它证明来源放行。新PR路径：本轮日扫/缓存/入口保护已本地实现仍待验收提交；真实文章获取、后续自然增量入箱、实测延迟、最新一页之外的高频来源补齐仍是未通过/未实现边界。所有既有PR合入也不能取代这些真实验收。


### 2026-12-02 12点自然日扫真实执行与失败分类

只读源SQLite确认今日批次complete=1，last_checked北京时间12:01:05、FOLLOW_TEMPORARILY_UNAVAILABLE，下次2026-12-03 12:00；证据/个人文章/inbox/cursor均0。日扫已执行，不能继续说尚未到12点或把10:38错误当最新轮记录。

最新worker固定事件为refresh/TimeoutException，worker.log修改时间12:01:03.473607；源码refresh本机HTTP等待上限15秒。来源日志最新连续片段自12:00:48.734014起，3877行开始第一页，3885行更新失败出现新的200013/freq control；来源日志修改时间12:01:05.196647。只输出固定类别/时间/行号，不输出原始URL、Cookie或日志。判断：工作台直接看到等待超时，同轮来源片段随后仍有频控返回，超时可能先于上游错误返回而遮盖该分类；片段关联无统一request id，不能宣称严格请求级因果证实，也没有本轮DNS失败证据。私有最小收据var/message-digest-local/daily-scan-first-run.json。

本轮没有手动微信请求、重试、重启、改配置或代码。后续按现有日扫规则次日自然执行；当前没有真实文章获取或自然入箱正例，功能PR仍等本人本地验收。已有PR收件箱基础与新日扫/来源待验收缺口分开汇报，全部现有PR合入不能据此称来源恢复。


## 公众号标题与链接来源探索：两路独立核验收敛

核查时间：2026-12-02T14:31:00.282671+08:00。范围仅公众号名称、标题和原文链接，不读取微信文章全文、不使用微信读书。来源探索与独立验证均由GPT6.1Sol中等执行，主控核对源码/公开索引并整合。没有安装工具、读私人微信DB、使用私人会话或手工重试现有WeRSS。

### 当前结论与验证

尚未找到已验证、能够完整无人值守追踪任意指定公众号的新链接替代源。官网推荐微信链接有真实正例；搜狗公开索引仅源码能力成立，本机一次请求HTTP200但响应体0字节，属于无可验证响应，不判作‘无公众号/无文章’。两者不能直接替代公众号身份明确的持续订阅。

| 路线 | 实际证据 | 判断 |
|---|---|---|
| 学校官网推荐微信链接 | [天津大学夏令营表](https://yzb.tju.edu.cn/xwzx/tkss_xw/202606/t20260624_324666.htm)公开列出2条mp短链；独立Agent本机读取官网17893bytes并提取，不访问mp目标；离线两链接差集1->重复0 | 可作‘官网推荐微信链接’独立来源。表仅学院/研究院名，缺公众号wxid/biz与微信原题，2026-06-24是官网专题日期，不证明当天新文或完整覆盖 |
| 搜狗公开文章索引 | [wx-search-cli网络源码](https://raw.githubusercontent.com/tjx666/wx-search-cli/main/src/search.ts)search与正文content分离，结果类型缺公众号字段，解析地址也可能带搜索时效参数；主控本机仅1次公开索引GET，200/0bytes，无后续跳转或微信请求 | 仅候选/主动搜索参考；不能保证稳定身份、永久链接、完整增量。私有证明var/lightweight-source-proof/sogou-public-index.json |
| 官方成功发布列表API | [WeChatPy源码](https://raw.githubusercontent.com/wechatpy/wechatpy/master/wechatpy/client/api/freepublish.py)batchget具有no_content=1开关；[silenceper客户端](https://raw.githubusercontent.com/silenceper/wechat/v2/officialaccount/officialaccount.go)由AppID/AppSecret建立凭据，发布列表不收任意目标号参数 | 依据SDK源码推断只服务所授权的开发账号，省正文不扩大权限；没有目标号运营授权不可当任意公众号读取API。官方文档站本轮未成功打开，未实调API |
| 本机微信订阅消息同步 | [服务方指南](https://wechatrss.waytomaster.com/guide)和[价格页](https://wechatrss.waytomaster.com/pricing)声明需要订阅/有效套餐、申请及本机授权；未验证可公开复用实现 | 仍需工具、兼容性、仅公众号元数据权限与实际增量核验；暂不读私人数据、不购买或安装 |

排除RSS/MCP同源包装：输出格式或调用协议不产生新的文章供给；仍需公众号后台会话的包装不能作为已解除200013的替代来源。

### 四类待办

1. 需要管理员处理：本轮无。尚无定位证明必须让管理员操作，未为凑类别创建Issue。PR174已合main b1def47c80a86cf4f8d8c3928cad9d25204fce13是平台主控来源报告；本轮未合该main、不覆盖其PlatformConnections/PersonalLogin/XHS文件，也不复用旧CI作新main组合结论。
2. 需要合入的PR：本轮无新功能PR；本地日扫/缓存版本仍按本人验收后再提。现有PR全部合入也不会补出缺失的文章来源权限或稳定供给。
3. 需要本人协助登录或测试：本轮无；当前没有已准备且通过来源验证的新登录流程，不要求重复扫码。公开分支推送确认仍按此前单独事项保留，本轮未公开推送。
4. 需要继续探索或开发：指定公众号身份可核验的自动新链接来源仍缺失。官网推荐链接若接入，必须作为独立补充源，不冒充当前关注公众号动态；下一步评估本机订阅消息仅元数据接入和可验证的运营者授权来源，再做真实首轮/次轮增量及无重复通知验收。

### 成果与责任

来源研究原始记录：C:/Users/13910/.codex/worktrees/wechat-delivery-final-fixes/ponyfish/var/lightweight-source-research.md。独立验证记录：C:/Users/13910/.codex/worktrees/wechat-search-cache/ponyfish/var/lightweight-source-validation.md；对应official-index-metadata.json与offline-delta-check.json均为忽略的证据，不进Git。主控本段统一交接，前述二Agent本轮探索已完成，并非仍在持续运行。常规简报通知已关闭，18点统一保存确认保留。

现有服务未重启、配置未变；真实日扫最后已知仍12:01超时且同轮上游出现新200013，0文章，不将一次官网历史样本或离线差集测试当作今日公众号自然新文投递成功。
