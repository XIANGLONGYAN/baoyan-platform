# 平台通知、申请日历与官网读取修复

日期：2026-11-15。基线main `e543af3fb`，本地分支`feat/notices-calendar`。本报告记录本轮实现与本地验证，不代表已合并或发布到yanluai.cn。

## 已实现

1. `/notices`顶部独立平台通知：管理员编辑纯文本标题/正文，确认发布给所有登录用户；列表、分页、未读筛选、本人明确标记已读及首次已读时间；刷新保留，读状态按账号隔离；管理员可撤回。普通用户请求发布/撤回会被服务端拒绝。复用现有账号`is_superuser`，服务器操作员用`baoyan-accounts grant-admin/revoke-admin --email <账号>`管理权限。本轮没有向真实用户发布消息或修改线上角色。
2. `/calendar`月历及导航：自动显示全部未归档申请的截止、面试、跟进、Offer确认时间，按北京时间归日，显示当前申请阶段并可打开项目。逐日新增/编辑/删除私人标记，含标题、备注、4种颜色、完成状态。服务端保存、创建回放、多窗口修订冲突和账号隔离；桌面显示单元格预览，375px显示事项数及当日详情。已有申请本身的数据格式不变。
3. 官网检索与读取：最多4条指定官方链接，填写后跳过搜索；不再把搜索域名硬限为edu.cn，结果仍校验五类官方域名；搜索次数少于学校数时显示覆盖提示，排除与目标学校不符的提取。公告专用安全直连读取器支持正文容器、中文编码、高校CMS内嵌PDF和PDF附件，并按情况回退至原生Fetch。逐页保留失败URL和原因，用户可据此更换详情链接或将扫描件交给已有图文模块。

存储仅在既有`official-notices.sqlite3`、`applications.sqlite3`新增表，启动幂等创建，无新服务、Key或依赖。前端类型由实际OpenAPI生成。另修正API检查对CRLF/LF的兼容，并把三处POSIX权限位断言限定在POSIX平台，保留业务断言；这不等于Windows ACL验收。

## 测试与证据

- 相关后端回归75项通过、1项排除：公告、申请、平台通知、日历、账号开通/重置、导师联系衔接及Web身份边界。补充一个读取跳转保护回归后，读取器7项全部通过；再补充标记删除/已删创建回放断言后，平台通知/日历4项通过。初轮发现日历直达路由遗漏，修复后补充真实HTTP断言并通过。
- 原始较宽回归曾有两项环境相关失败：账号链接的POSIX权限位断言已调整后通过；旧`test_spa_routes_assets_and_private_files`在Windows创建符号链接时报WinError 1314，最终命令排除这一项，没有删除或改变该安全测试。新日历直达与真实浏览器页面刷新另行验证。不声称完成整仓、Linux权限或Windows符号链接防护验收。
- 前端`npm run api:check`（12模块）、`npm run typecheck`、`npm run build`通过；接口有变更的两份生成类型已更新，其余生成文件只恢复原有换行，不混入无关内容。
- 实际FastAPI、SQLite、构建产物及Edge无头浏览器7组流程通过：管理员发布/刷新；指定官网链接提交；申请事件及北京时间跨月；新建标记/刷新/完成；375px选择日期和编辑弹窗；第二账号未读/已读持久化、无发布权及日历隔离；管理员自身仍未读及撤回。无JavaScript页面异常。该浏览器验证没有触发真实模型或采集队列。
- 桌面1440px和手机375px复核平台通知、月历、当日列表和编辑弹窗；窄屏无整页横向溢出。截图位于忽略目录`var/notice-calendar-qa/`，文件为`notices-desktop.png`、`notices-mobile.png`、`calendar-desktop.png`、`calendar-mobile.png`、`calendar-mobile-editor.png`。均为合成账号/内容。浏览器脚本、结果JSON和JUnit XML也在该目录。
- 临时服务只绑定127.0.0.1:18132，浏览器/服务退出，临时账号和数据库随测试目录清理；真实账户、公告、申请与订阅未改动。

相关回归命令：

```powershell
backend\.venv\Scripts\python.exe -m pytest backend/tests/test_calendar_bulletins.py backend/tests/test_notice_reader.py backend/tests/test_official_notices.py backend/tests/test_applications.py backend/tests/test_accounts_closed.py backend/tests/test_mentor_outreach.py backend/tests/test_web.py -q -k "not test_spa_routes_assets_and_private_files"
backend\.venv\Scripts\python.exe -m pytest backend/tests/test_notice_reader.py -q
```

## 华理真实公开页面

用户提供`https://hgxy.ecust.edu.cn/2026/0907/c14589a193138/page.htm`。实际HTTPS200，HTML约34KiB；标题为“化工学院2027年接收外校推荐免试研究生提前面试通知”，发布时间2026-09-07。正文容器几乎没有文字，使用`div pdfsrc`嵌入附件，解释了仅读HTML时会丢失通知正文的原因。

修复后的读取器实际跟随同校官网PDF，取得约1113字符的带标题、发布时间、附件链接及正文的来源快照，包括面试安排、报到材料、9月13日前预报名等内容。证据`var/notice-calendar-qa/ecust-read.json`。这是实际网络读取与PDF文字提取，未调用真实模型提取，也未新建生产通知记录。

附件的“9月13日前”未单独写完整年份，原有规则仍保持：不可从“2027入学”自动补为“2027年9月13日”；需要本人核对。扫描PDF、验证码/登录、复杂JS、所有学校/学院的覆盖与日期语义仍未全面验收。

## 发布准备与边界

本地新增路由、数据库启动创建、权限命令、API类型、模块说明和测试均已准备。上线应沿现有功能PR检查→合并main→自动发布流程，随后用合成账号验证真实HTTPS并清理。真实管理员角色应只授予用户明确指定的已有账号；授予角色不重置密码、不重新开通注册。当前未提交、推送、合并、部署或改动任何真实账号权限。
