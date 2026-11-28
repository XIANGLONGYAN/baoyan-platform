# 经验搜集导航与来源回归

2026-11-28，基于原PR131固定81311e314c，仅本地补交，未推送。

联合八支验收复现：请求在途点击收藏夹，旧响应通过已卸载组件setParams拉回旧搜索；mounted守卫可修跨栏目，但历史session中点击同页导航仍复用组件，旧响应覆盖新页。当前按真实location身份分隔会话视图，并区分本组件自身登记的开始/完成URL更新；外部导航/后退/切换session退休旧视图，未挂载响应不提交。自身URL更新不重挂，追问、失败提示和缓存重开正常。

同批保留个人收藏正文的来源标签；关闭阅读窗不挂载正文；无可靠平台标题时“ 小红书链接”只作显示占位，不提供复制成平台标题。

行为对照：原版延迟响应先红；修复后1440/375均覆盖跨栏目与同页导航的迟到响应、历史与追问、失败后重试、来源过滤及QQ-only拒绝。完整library-summary-browser两视口通过，既有私人正文、候选标题、摘要、收藏重开与账号隔离保留。build含TypeScript通过。平台/模型受控，不是本轮真人平台取文。

脚本：frontend/tests/experience_search_browser.py、library-summary-browser.py。红测var/same-route-red.log；绿测var/same-route-final2.log和original-library-regression.log。联合组合另保留8个真实PR祖先，未替管理员合入。

2026-11-28 实际队列阻断：旧TaskStore没有expose_login_recovery，不能将此前模拟round恢复算完整队列验收。新增事务方法只把同owner、未取消、failed/partial且明确LOGIN_REQUIRED的evidence任务转为本人可见原任务；verification、限流、超时不暴露。保留warning-only旧partial，finally仅删除未被提升记录。

新增实际TaskStore+SQLite Huey+认证Web API测试：experience-round首次真实入队，受控上游LOGIN_REQUIRED，helper提升持久任务且可回读；第二账号详情与retry均404；本人POST retry-login返回202，同一ID仅第二次执行；完成后experience-recover只回填此原任务、重复调用幂等且无第三次入队。外部采集器与模型为替身，不是本轮真人平台扫码。此前1133全量通过未覆盖这个缺失方法，不能替代本专项。

旧格式入口追加：_evidence现在使用既有login_issue分类partial/error=null/warnings的明确登录中断，使恢复helper实际有机会执行。等待/清理测试同时覆盖新error字段和旧warning-only格式，verification仍不暴露扫码任务，其它普通partial警告保持原行为。15项实际存储/队列边界专项通过。

## 2026-11-28 #133 CI 冷加载目的页竞态

固定基线 d8b2ce37ad47a244071cf29153fdabe3161415d4；真实失败运行 https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/46140732611 ，job 140965894213 第15步，experience_search_browser.py原182行：已经导航到收藏夹，释放旧轮次响应后又回到旧session。

目的页LibraryPage是懒加载模块，URL先改变、旧组件可能仍挂载，单独mounted检查不足。发起检索前确认仍在该实例路径；响应返回时同时核验mounted、实际window路径和URL的session仍等于本次请求ID，再写结果和URL。没有改变检索后端或资料读取语义。

回归通过拦截LibraryPage脚本刻意保留旧组件，且先等待pending_assets非空，再释放旧round，保证不是缓存绕开该条件。旧生产构建在Linux同一对照稳定失败（被旧响应拖回session）；修正版1440/375通过。另在历史session载入后明确等待本人原问题恢复，再编辑；同时断言被hold请求的query/session，避免测试自身300ms恢复竞态。

独立树 D:/ChatGPT/保研agent/outputs/core133-ci-navigation-fix；本地原始日志 var/ci-navigation-proof/linux-old.log、linux-fixed.log、windows-fixed.log。前端生产构建含TypeScript通过。Linux实际运行使用 /srv/yanluai/current/backend/.venv/bin/python，PYTHONPATH=backend/src:/tmp/pr110-deps，BAOYAN_CHROMIUM_EXECUTABLE=/home/guo/.cache/xiaohongshu-mcp/browser/148.0.7778.215/browser/chrome，LD_LIBRARY_PATH=/srv/yanluai/qa-libs/usr/lib/x86_64-linux-gnu；执行 frontend/tests/experience_search_browser.py。前端dist为本树Windows正常npm build产物，未宣称Linux重新安装依赖或全量后端。

#135存在同根因，由另一执行者修LegacyExperienceSearch，提交集成时应保留双方组件及测试的既有差异，不重复重做后端。

最终本树验证：Linux Chromium 1440/375完整脚本通过，Windows Chromium 1440/375通过；api:check通过，npm build（含TypeScript）通过。CI随后多个工件步骤报No files were found，是前面的验证中断导致相应页面步骤未执行，未修改工件规则掩盖首错。
