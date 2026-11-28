# 官方个人主页补录

## 2026-11-25 最新范围：中国机构

用户要求仅中国机构导师检索（内地/港澳台，按机构所在地，非国籍）。homepage_search_scope表独立保存china/foreign/unknown及原因，历史搜索状态保留；research过滤china，drain过滤cohort且仅重试该cohort临时错误，避免外国记录造成循环。分类使用已有名称信息作操作初筛，不作为官方地域证明；东京大学、日本东北大学、厦大马来西亚分校等中文名境外机构排除，学校字段为人名杂项则unknown。

当前缺主页队列统计：中国18736＝未搜15658＋临时101＋未解519＋核验2452＋多候选5＋既有归属冲突1；外国3469、机构不明1142。外国历史核验23条保留，不自动删除；不明机构先修正身份再安排检索，不按中文文本强行归中国。与40008位全库总数/已入库主页覆盖不是同一口径。当前worker因先前402停止，本轮未重启。

## 2026-11-25 用户授权自动登记新官网域名与恢复

用户明确排除第三方、授权新域名经验证后自动登记，无需逐项审批。改造取消未登记域名一律排除：对于新的教育/科研域名根，独立读取机构首页，要求标题和正文包含本校名称且未跨域跳转，通过后记录school/domain/url/正文证据/时间/响应哈希到trusted_school_domains。候选个人页仍单独核对姓名标题、正文及院系；域名登记不能代替导师核验。非教育域名的新机构官网保留待核对，不凭学校名称出现在新闻中自动信任；国际学校别名尚需明确证据映射。

分层三组查询包含详细院系和站点限制、学校姓名不限制域名、姓名精确检索；英文学校多语言附注去除、查询有长度上限。搜索轮次各自记HTTP/查询，PDF/Office/压缩包不再按HTML读取，页面流式读取限制2MB防止MemoryError。没有实现验证码绕过或动态浏览器回退，202/403/412继续保留失败日志。新域名证据随主页增量一起保存，应用构建重新验证归属证据。

2026-11-25充值后实际探测DeepSeek返回200；Auburn大学首页在线读取验证通过（https://www.auburn.edu/）。旧失败/临时错误结果写research_attempt_history留档，原traversal_cohort保存为traversal_cohort_v1_archive，新轮固定20892位（原pending14247+unresolved6598+retryable47），不重搜2449个旧verified。新后台日志traversal-v2.stdout.log/traversal-v2.stderr.log；实际开始出现新域名登记（北京大学/pkusz.edu.cn）。任务尚未完成，后续以SQLite状态实时查询为准，原检索结果未经归属冲突复查不自动写主库。

## 2026-11-24 全量22449位遍历任务

用户明确要求继续处理全部22449位pending并记录失败原因。新增run_homepage_queue.py，固定traversal_cohort名单，每批200位、每条结果立即提交SQLite，后台隐藏进程持续运行直到名单遍历完；原662个verified、230未解决和6个冲突不混入本轮名单。入口用已有DeepSeek官方search，Key仅从私有.env读取用于认证，不输出。最多4条并发，429/5xx最多3次退避，普通网络/响应错误记录retryable_error并继续，整轮结束后最多2轮重访；401/402停止并保留剩余pending，不能把未执行当未找到。

私有目录var/homepage-directory-live-20261124：homepage-research.sqlite3逐导师profile/status/result，traversal-progress.json每200位快照，traversal-failures.jsonl实际已处理失败原因（pending不应计失败），traversal.stdout.log和traversal.stderr.log运行日志；中断时traversal-interruption.json记录停止原因。最终complete=true要求名单无pending且无retryable_error，unresolved表示已遍历但未核验成功，不能认定无官网。不得同时启动第二个worker；续跑先确认原进程已退出，再运行同一命令同一目录。

```powershell
python scripts/mentor_knowledge_base/run_homepage_queue.py --database <40008位v4/mentors.sqlite3> --output <现有检索目录> --env-file <私有.env> --batch-size 200
```

2026-11-24北京时间20:38启动，20:41检查首400位已处理：271核验、112未解、17临时错误，22049待处理；此为中间快照，后续以SQLite实时统计为准，未声称完成。5项专项测试通过，覆盖队列排空、固定名单、临时错误重试、失败原因导出和余额错误保留pending。检索结果本轮先留证据队列，需最终归属冲突复查后再建数据版本，不自动激活或上传服务器。

## 最终共享主页复查修订

663条初验中发现1条FranklinKim与已有Franklin Kim档案共用官方主页，转existing_profile_owner_conflict，不自动合并身份。因此最终补录662位，有主页17323、缺失22685。中间homepages-enriched-20261124-v5标记ready=false，正确成果为homepages-enriched-20261124-v6；检索队列662 verified、230 unresolved、5 ambiguous_candidates、1 existing_profile_owner_conflict、22449 pending。旧文663数量为隔离前历史，不作最终交付数。

应用边界新增与旧主页归属冲突检查，遇到另一导师ID已占用主页即拒绝构建，相关回归通过。仍未处理全部缺口，不得称全量完成。

2026-11-24用户授权补齐40008位扩展版缺少的官方主页，基线`reviews-expanded-identities-20261124-v4`：有链接16661、缺失23347。代码在评价工作树内，真实检索队列/文本证据/数据库均保留Git忽略的私有var目录。未自动修改生产或既有本地current。

工具`find_official_homepages.py`：用SQLite jobs持久保存pending、verified、unresolved和ambiguous_candidates；优先读取已有精确学校/姓名/院系目录候选。198位具备候选，实际逐页HTTP访问。学院域名扩大到相同高校教育域名根，避免仅允许某个学院；仅依据已存在学校来源登记域名，未登记的域名不能自动接受。姓名必须出现在个人页标题与正文，院系必须出现于正文；多目录主页候选隔离，不自动选择第一个。

Bing测试查询返回无关结果，Google/百度/DuckDuckGo分别有跳转/验证码限制，因此批量搜索改用已授权DeepSeek官方原生search接口，实际读取官网页面核验，搜索摘要不作为入库正文。配置文件只在进程内读取用于认证，不把密钥写日志。不得用非官方中转服务接收现有官方Key。命令示例：

```powershell
python scripts/mentor_knowledge_base/find_official_homepages.py --database <基线mentors.sqlite3> --output <私有检索目录> --limit 500 --env-file <私有配置>
```

`--candidate-only`只读取已有目录精确候选，后续同目录命令只取pending，默认不反复重试失败项。每轮结束导出verified-homepages.jsonl和report.json。报告源库哈希必须与应用目标基线一致；调用时不得将正在写入的SQLite用immutable方式读取，工具该模式仅用于静态版本。

`apply_homepage_research.py`在新版本中只填空主页及证据，不覆盖已有主页、不改学校姓名院系；分类主页标记和三个JSONL快照同步。检查原records/attachments/别名/关键词关系不变、主库人数不变、SQLite完整性/外键通过；新版本不自动激活，失败不留ready manifest。

```powershell
python scripts/mentor_knowledge_base/apply_homepage_research.py --source <基线版本目录> --research <已完成检索目录> --destination <私有版本库根> --version homepages-enriched-20261124-v5
```

本轮新队列处理898位（198目录候选+700原生搜索），核验663位、230未解决、5多候选隔离，22449位仍pending；前轮无效Bing100位在旧队列另存，不能混算成功覆盖。663位补入新版本，基线16661→17324条链接，缺失23347→22684。剩余22684包括待检索和本轮未解决，不代表无主页。4项针对测试通过，含学校域名、个人页身份拒绝、只补空值完整构建及来源保持。

最新成果私有`var/body-library/versions/homepages-enriched-20261124-v5`及`var/homepage-directory-live-20261124`。本轮没有声称23347位全量完成；官网已读取核验仅对应本批checked_on。随后应继续队列、完善无登记学校的官方域名证据及失败页面的动态读取；动态读取或同名消歧需保存实际证据，不能弱化匹配规则凑数量。
