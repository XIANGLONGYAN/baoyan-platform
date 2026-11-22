# 当前项目状态与下一步

## 2026-11-23 导师知识库分支提交检查

- 用户授权在`feat/mentor-library`提交当前实现；只提交代码、测试、锁文件和文档，真实版本库、附件、账号、人工标注材料与诊断输出保留在忽略的`var/`。不推送、合并或发布。
- 本轮提交前导师相关42项测试通过；前端API一致性、TypeScript、10项首页/材料测试及生产构建通过。暂存范围35文件，未包含真实数据和附件；完整Linux与内容质量验收仍按下文待办执行。
- 完整差异按目标`origin/main`复查，纯换行生成文件不纳入实质修改。当前仍为全库姓名检索与研究线索匹配基线；仅310位主库导师有directions，独立人工标注、完整研究证据召回、Linux全量CI、真实模型与HTTPS验收尚未完成。

## 2026-11-22 首轮推荐标注材料与诊断

- 新增`scripts/build_mentor_review_batch.py`，固定当前数据/词典/规则及画像哈希生成30份合成画像，覆盖10个方向、中英文及明确地区/招生限制，21开发/9保留。输出位于忽略的`var/mentor-library/review-round1-final`：候选名单.csv（105组）、标注依据.md、指标.md/JSON、错误案例.md，另有cases、待人工labels和文件哈希manifest。
- 独立人工标注尚未完成，标签留空，Precision/Recall/NDCG及真实推荐覆盖为null；不冒充人工金标准。实际输出30个已符合候选、15个待核实候选，22/30请求没有已符合结果，只有4个请求填满Top5。确定性身份/字段引用错误及未知条件冒充符合均0，不代表内容质量通过。
- 确认主库仅310/4,339条具备directions。机器学习等多个方向在本次主库方向/学科/院系字面池无命中；官网目录另有97条记录含机器学习或machine learning文本，但尚未接入完整研究证据召回，需身份和来源核对后补链路。原始记录存在不等于可推荐研究档案充足。限制案例的空符合列表与无数据案例分开诊断。
- 新增评测材料行为测试通过：不伪造人工标签、不把待标注当0分、不覆盖已有标注目录。后续由对应学科人员审核CSV并扩充独立候选，才计算质量指标；当前为可标注材料和程序/助手来源诊断，非人工评测完成。

## 2026-11-22 全库检索范围调整

- 按用户确认，姓名查询默认scope=all，画像召回取消domestic过滤，覆盖全部入库机构；scope/city登记保留，显式姓名筛选仍可用。未知城市和无法核验的画像限制仍列待核实，页面明确不保证适用于国内保研。
- 新规则版本literal-evidence-all-scope-v2，历史报告不改写。新增境外/未知记录可召回及城市未知不冒充符合的回归，专项17项通过；API类型生成/核对、TypeScript和生产构建通过。尚未上线。

## 2026-11-22 导师库导航与备份说明同步

- 本地主要导师入口已指向`/mentor-library`，模块内画像匹配进入`/mentor-library/matching`；旧联网与两样本页面明确标注并保留历史入口。已验证联网ready=false时库内推荐仍返回5位、状态succeeded、模型调用0次。前端API/类型/构建及10项测试通过，尚未上线。
- 模块README和frontend说明已按实际导航更新；补充完整backup snapshot/restore命令、恢复目录及维护窗口要求，区分本地恢复4,339位验证与尚未完成的生产备份自动化/服务账号验收。

## 2026-11-22 导师知识库接入（本地开发，未上线）

- 独立工作树`D:/Projects/baoyan-platform/var/worktrees/mentor-library`，分支`feat/mentor-library`，基于本机缓存`origin/main affb347a4`；原`feat/daily-checkin`工作区及未提交改动保留。方案见[定稿](mentor-library-integration-plan.md)，实现见[模块README](../backend/src/baoyan/modules/mentor_matching/library/README.md)。
- 已实现版本化审计/导入/激活、SQLAlchemy只读查询、姓名/别名/模糊候选、详情/评价索引/授权附件；术语证据、研究线索排序、同画像比较；账号隔离推荐任务、幂等、Huey模型解释选择及程序渲染/引用校验、离线覆盖评测工具。新增页面`/mentor-library`和`/mentor-library/matching`，原页面保留。
- 真实交付包19项哈希通过，4,339主库/分类/详情关联无错误，评价1,108/来源474/有评价导师345，2,083处工作簿姓名/学校定位全部通过。3组同名不自动合并。私有审计和本地版本位于本工作树忽略的`var/mentor-library`，真实资料不入Git。
- 本地数据v2含70个来自交付官方目录的机构登记，覆盖640位导师；其余地域unknown，不能以全库4,339位冒充国内推荐范围。登记仍需逐机构地域覆盖审计。当前规则只按研究线索排序，不是全面方法/经历/资格评估；不能结构化核验的限制列为待核实。
- 新增专项13项通过；导师相关37项通过（之后增加的兼容修正已专项复验）。前端16模块API核对、类型、构建及10项首页/材料测试通过。两项Skill官方校验通过。Windows全量因fcntl收集失败；排除部署测试后89通过/1跳过，遇到既有POSIX 0600断言与符号链接权限共3项失败停止，不能报全绿。日志`var/mentor-library/full-windows.xml`和`related-tests.xml`。
- 已本地浏览器验证姓名→详情直达、画像→新规则推荐5位（非模型调用）。曾发现导航标题误报未找到、服务账号无私有版本读取权限、早期任务缺新版本字段导致历史500；已修复，最终窄屏/历史/比较需按后续验证记录续写。预览端口18143仅本机、合成账号，不依赖旧PID恢复。
- 尚未提交/合并/发布，未真实模型调用或HTTPS验收；当前机器未发现gh/workbench及香港配置入口。后续继续严格差异审查、地域和偏好规则、LinuxCI与人工相关性样本、完整私有备份恢复，再发布验收；不把本地成功写成线上服务。

## 2026-11-21 PR #38 异常模型缓存恢复

- 判断文件的启动去重和更新共用固定锁文件，覆盖读取、合并及原子替换。双进程回归覆盖清理与写入、两个导师同时写入。

- 同步 main 19da421b5，项目状态文档同时保留主线发布记录和评论调研记录。
- 校验要求模型结果为对象、items 为列表且每条为对象。异常原文及用量由原续跑记录保留。离线回归覆盖空列表、null 和 [null] 后续恢复，以及完成后重跑不再调用模型。
- 第二轮复审补充逐字段校验，覆盖 ID、标签和引用字段误填列表。审核处理的是副本，失败缓存保留原始结果，续跑成功后可直接复用。
- 补充搜索异常恢复后，判断文件按学校、导师、帖子替换对应判断。已有重复判断按相同范围及评论 ID 保留最后写入的一条。回归同时检查状态、用量、补搜和实际判断文件，并覆盖判断文件写入中断后的恢复。

## 2026-11-13 PR #38 不完整模型结果恢复

- 自审复现旧逻辑连续两次运行均报 Incomplete model labels，根因为无条件复用未校验的 raw_evaluation。
- 续跑先重新校验原始缓存，失败则保存原始结果及校验错误到 failed_evaluations 并重新分析。model_usage 保留全部调用用量，成功校验的结果继续复用。 补充搜索要求有效的 next_action 和非空文本 query_suffix。旧记录的分析已完成但搜索尚未完成时，先校验搜索决策，无效则归档并重新分析。
- 重试入口为使用原 targets、output-dir、private-dir 参数再次运行，CLI 帮助与连接器 README 已说明。
- 定向回归 16 项通过，包含首次不完整后成功恢复、累计两次用量、成功后复用，以及旧 raw_evaluation 成功和失败两种情况。
- 已同步 origin/main，project-state 冲突保留双方记录。完整后端回归和 PR 最新提交 CI 结果随后补充。

## 2026-11-12 PR #38 评论循环复审修复

- PR https://github.com/XIANGLONGYAN/baoyan-platform/pull/38 ，沿用 codex/xhs-comment-pagination 分支，等待管理员侧复审与合入。
- backend/examples/comment_agent_loop.py 根据验证、登录失效属性和服务错误码暂停整轮，覆盖 HTTP 500 返回安全验证的情况。
- 判断记录按学校、导师、帖子三元组查找，共享帖子缓存，各自保存导师分析与判断。
- analysis_status 与 query_probe_status 分别保存步骤状态，补充搜索失败后保留分析，续跑继续搜索。兼容旧记录中的 evaluation 和 query_probe，恢复候选队列。
- 离线验证使用模拟接口与模型。WSL 按仓库完整命令运行后端测试，428 项通过。补充候选队列恢复用例后，定向测试共 13 项通过。Windows 完整测试在 test_deploy.py 收集阶段因 fcntl 缺失中断，完整结果以 WSL 为准。
- 真实采集、付费模型调用和部署尚待管理员侧验收。本次变更集中在示例脚本、行为测试和此交接记录。
## 2026-11-21 信息调研工作台首批

- 2026-11-21：信息调研默认使用智能调研（模型未配置时回到关键词采集），以现有小红书 Skill 指导检索计划、证据筛选和主题引用。联网找导师和匹配比较均可将单个候选的公开身份字段预填到调研草稿。桌面及窄屏证据见 [信息调研验收](frontend-review/information-search/README.md)。

## 2026-11-19 五模块整合交付（待用户审核）

- 独立工作树 `yanlu-wave-integration`，交付分支 `integration/five-module-delivery`，基于main `291bf3e71`，合并PR42–46的原始提交并保留每模块报告，解决文档追加冲突。
- 资料、导师意向、信息库/消息、题库/练习、申请任务/依据五块增量均已接入；主对话统一模块内导航和标题，八个全局业务入口继续沿用。
- 整合完整后端489项、前端API/类型/构建/10项、导师Node3项通过。主对话独立本地合成8组浏览器检查通过，1440px/375px、原会话缓存切换、筛选刷新和五块页面导航有据，0外部调用。原模块各自还有更完整的页面与隔离验证。
- 真实模型有限样本由面试9次32781成功Token与信息整理1次1016成功Token组成，不重复执行。语音视频、全国导师覆盖、微信QQ真实平台联调等剩余项见[整合验收](frontend-review/five-module-integration/README.md)。
- 当前main和生产仍为291bf3e71；交付通过PR供用户审核手动合入，尚未发布。本轮临时数据不入Git，旧工作树和同事资料保留。

## 2026-11-18 申请模块扩展（独立分支，待用户审核）

- `yanlu-application-expansion`／`feat/application-readiness`基于main `291bf3e71`；首批`566a38a97`完成固定项目／材料版本的只读检查及同份MD/JSON下载，后续独立提交增加排序理由、任务完成/延期/归档、联系与结果依据/撤回/历史和个人结构化导出。
- 继续使用原申请入口、Cookie身份、项目/材料/画像版本、回执与修订冲突；三张扩展表不改原项目JSON，旧式整份保存和首页勾选不清除扩展。日历只增tasks数组，保留原节点与标记接口。不改共享jobs、模型、web装配或全局侧栏。
- 启用PR40可选依赖后完整后端450全部通过，前端API/TypeScript/构建及首页6项通过；真实本地服务配独立headless Chrome，10组主流程、4组失败/冲突流程及排序冲突恢复3项通过，1280px/375px截图已查看，无模型/采集调用。仅合成账号，本轮不是线上或模型复验。
- 功能编号、接口、兼容点、截图与失败修正见[本轮报告](reports/application-expansion-2026-11-18.md)。未合并/部署，不恢复历史准备计划WIP；后续由主对话审核并交用户手动合入。

## 2026-11-18 私人意向导师（独立分支，待用户审核）

- `yanlu-mentor-intents` / `feat/mentor-intents`，基于main `291bf3e71`。新增`mentor_matching/intents`和`/mentor-intents`，从原发现候选加入；固定导师/画像/来源，私人备注、标签、本人优先级/顺序、归档恢复、不可变选择历史、筛选、2—4位比较、CSV/JSON及单导师准备/材料/申请聚合。手工目标明确未核验；个人来源台账不代表全国覆盖。
- 新私有`mentor-intents.sqlite3`只新增库和三表，不改旧任务/账号/画像/材料/申请历史。原Start、MentorContext、task+候选序号兼容，意向继续准备使用冻结快照；旧Node图谱、咨询、反馈、职业探索和导出保留。学生评价不参与新排序，本人优先级为明确私人选择。
- 完整后端448项、前端API类型/TypeScript/构建、首页6项和导师Node3项通过。独立headless Chrome合成13组真实页面流程通过，1280/375px、下载、刷新、双窗口冲突和登录返回有据；0模型/搜索/外部网页调用。证据见[页面验收](frontend-review/mentor-intents/README.md)。本批尚未合并/部署，不作线上或真实内容质量验收声明。
- 公共改动仅web.py新增存储/路由装配、App.tsx新增页面、navigation.ts新增路由标题元数据、AuthProvider.tsx允许新页面登录返回，以及API生成脚本；侧栏/首页/全局样式、jobs/http/模型层未改。材料和申请只读聚合、继续复用原交接，不建立第二套正文或联系状态。
- 待继续：原Node候选直接导入统一比较、跨任务全局导师身份/合并、手工目标编辑/有据合并、真实院系知识库及规则适配、DOI/作者消歧、批量准备、首页摘要集成。jzk/gby权威采集范围和215/90队列仍待交接，未启动采集、邮箱或申请。

## 2026-11-19 面试题库与练习扩展（PR待审，未部署）

- 独立树yanlu-interview-expansion、feat/interview-question-bank，基于291bf3e71；题库/来源/年份/答案要点版本/归档/历史题冻结导入、题库选题练习、材料历史选版、本人确认的经历准备卡、原题与复盘项关联重练、历史分页及完整六环节。原快速2—10题、旧API/指纹/会话/worker与末题契约保留，新增接口和表，不改公共装配。
- 真实模型隔离两题选题+六环节完成，9调用32781成功返回Token；未改生产数据或发布。合成Chrome页面含双会话均缓存后的保存状态回归、桌面/375px。完整范围、接口、证据与剩余项见[验收报告](reports/interview-expansion-2026-11-18.md)。语音视频未实现。

## 2026-11-18—19 私人信息库与消息网页（待审核）

- 独立工作树`yanlu-information-library`、分支`feat/private-information-library`，基于main `291bf3e71`扩展，首批提交`424cbb0b8`。原小红书、公告、图文、任务与材料历史保留；无新Goal或线上部署。
- 新`/research/library`：结果筛选、固定原文收藏、标签/私人笔记、取消恢复、跨任务文字检索、固定来源选择→显式一次模型整理→TXT材料保存。新独立库`information-library.sqlite3`；原库不搬迁，材料仍经既有接口，引用存在不等于语义全面正确。
- 新`/research/messages`：PR40微信/QQ后端的Cookie网页桥接、个人订阅/主动导入/分页/已读，复用PR41院校feed与平台通知汇总。原stdio/签名回调保留；不修改进程owner，不给网页用户新增群权限；授权撤销后历史隐藏。打包补已有message-sources extra，QQ服务仍需独立配置与真实联调。
- 已完成本地合成浏览器桌面/375px及双账号检查；香港单次真实整理样本1模型1016成功Token，只用合成来源，原进程已终态且临时源码清理。本轮没有真实小红书/微信/QQ采集联调或外部推送；与合成模型页面证据分开。
- 接口、数据兼容、截图、检查与失败修复边界见[验收交接](reports/information-library-2026-11-18/README.md)。后续经PR由主对话/用户审核并手动合并，不自行合并或部署。

## 2026-11-18 PR #41 审核修订

- 继续使用 `feat/notices-calendar` 和 PR #41。正文解析器统一处理 HTML 空元素与自闭合标签，防止 `<br />`、`<img />` 等提前结束正文；新增6种标签形式的回归样例，核对后续材料段落、完整截止时间和截断标记。
- 同步 main `8a1091f69`，解决本文件及 `NoticesPage.tsx` 冲突；保留指定官网链接输入与首页搜索词带入。日历收进“申请管理”模块内导航，保留 main 的八个侧栏入口。
- 本次相关后端94项通过，排除1项需要符号链接权限的旧 Web 测试，包含公告读取/栏目发现/关注、平台通知/日历、申请、闭站账号与 Web 回归。前端12模块 API 类型核对、TypeScript、首页导航6项测试及生产构建通过。Windows 全量后端验证不能视为通过：部署模块依赖 Linux `fcntl`，原有账号测试的 POSIX `0600` 断言在 Windows 失败；完整 Linux 回归仍以本次推送后的 PR CI 为准。
- 本轮浏览器交互与窄屏复验未完成：Computer Use 浏览器连接服务不可用，随后因无法校验当前 URL 被工具停止。HTTP 路由核对不能代替浏览器验收。未合并 main 或部署；由用户审核后手动合并原 PR。

## 2026-11-18 官网栏目双向发现（本地）

- 按用户提供的华理、复旦和过程所路径更新通知后端：官网首页菜单/通知板块“查看更多”向下发现栏目，历史详情通过面包屑/具名栏目链接反向发现；实际href与分页跟读，不猜URL父路径。新增`discovery.py`及行为测试。
- 搜索拆为预推免、夏令营、历史年份、官网入口，去除组合年份和“上次检查以来”查询；关注预算4搜索/8页。SQLite私有`notice_sections`按账号及学校/topic缓存栏目和发现路径，重新读取、失效后回退搜索；有限预算仍报覆盖不足，不推进失败水位。不是完整官网权属库或无限历史遍历。
- PDF.js解包并重新校验目标，正文PDF附件避免再作为模型候选重复跟读；正文外发布时间保留；内部发现元数据不改变公开API。沿用TLS、公网IP/重定向防护，未加服务或依赖。
- 实读华理化工/材料入口、复旦首页“查看更多”、列表、详情PDF成功；复旦2027年部分专业接收推免报名通知真实模型提取通过（首次3117返回Token）。过程所示例证书校验失败，原生Fetch备用亦失败，记录`OFFICIAL_TLS_INVALID`；反向流程离线测试不等同该真实来源通过。
- 未部署、未提交/推送，未改真实账号/关注配置或发消息。验证细节见[栏目发现报告](reports/notice-discovery-2026-11-18.md)。

## 2026-11-18 真实模型关注链路验收（部分来源失败）

- 用户已完成本机根目录`.env`，预检读取官方DeepSeek与`deepseek-flash`成功，未输出密钥。已使用独立临时账号/数据库、本地HTTP和实际Huey调用真实搜索、官网/PDF读取及模型。最终为`passed_with_source_failures`：华理化工学院成功，华理材料学院查询返回零官方结果，复旦化学系PDF.js预览/HTTP链接未有效读取；不能称3学院全验收通过。
- 修复真实模型把学校和学院合填为school时被误拒的问题：仅关注任务、模型校名包含目标学校、原文含该学校且身份引文含学院及招生语义时归一化校名。普通搜索仍保持原证据规则，缺学校/学院原文不放行。另修复本地验收Huey连接未关闭导致Windows清理失败。
- 华理HTML及内嵌PDF、真实提取、首次基线、受控缓存缺口后补充发现消息、已读/重新登录保留、10分钟重复检查和双账号隔离通过。增量是临时账号缓存缺口重放，不是学校现场发布；滚动新闻浏览器本轮未用真实数据重验，沿用11月15日合成浏览器记录。HTML与其附件仍可能按不同URL分别保存通知，跨URL内容去重待完善。
- 首轮真实模型3次7874成功Token，诊断1次2924，最终两轮7次18750；共11次29548成功返回Token，搜索/Fetch探针另计，不推断实际账单。24项相关离线测试通过。本地18135已停，最终临时账号库清理成功，真实用户数据未改；未部署。详见[真实验收报告](reports/notice-following-live-2026-11-18.md)。

## 2026-11-15 真实模型本地验收准备

- 用户要求调用真实模型验收关注院校链路。本地根目录及backend均未配置`.env`，当前进程也无模型密钥；已创建忽略的根目录`.env`，预填DeepSeek官方地址与`deepseek-flash`，等待用户在本机填写`MODEL_API_KEY`。未向聊天输出密钥，未进行真实API调用。
- 新增`scripts/check_notice_following_local.py`：独立临时账号/数据库、本地HTTP登录、真实Huey排队、官网搜索/读取/模型提取、首次基线、受控历史缓存缺口重放形成增量通知、已读持久化/去重/隔离和清理。非现场等待学校发布新通知，浏览器新闻栏仍需另验；默认3学院，可从JSON覆盖。
- 脚本语法检查通过；`--preflight`实际返回`MODEL_NOT_CONFIGURED`，因此真实链路尚未执行或验收通过。配置与Windows执行命令见`frontend/README.md`，报告写入忽略的`var/following-live/report.json`。用户填好密钥后继续真实调用，禁止把先前合成验收当成真实模型结果。

## 2026-11-15 关注院校增量通知与滚动新闻（本地）

- 继续`feat/notices-calendar`，官方公告新增3—7个高校/学院关注设置，支持官网栏目直读与入学年。保存启用、登录和回到浏览器标签页触发检查；同账号10分钟内不重复启动，正在检查不重复派发。复用账号、现有SQLite和Huey worker，没有增加服务或依赖。
- 每学院独立保存成功检查时间，首次成功建立基线；之后新增、原文变更或补充发现形成个人站内消息，读状态绑定版本。目标高校/学院不符则排除；读取失败或覆盖受限不推进时间。额度/认证错误停止本轮并暂停自动检查，队列错误显示在页面。
- 公告顶部连续滚动最近50条消息，支持暂停/继续、点击详情、已读联动；全站顶部显示关注消息未读数。关注进度5秒刷新、消息15秒刷新；设置和新闻按账号隔离。
- 专项测试、桌面/375px浏览器和最终检查详见[本轮报告](reports/notice-following-2026-11-15.md)。本轮以合成官网和模型验证流程，未进行新的真实官网/模型全链路测试，有限搜索和页面预算不保证发现所有官网更新。
- 本地代码尚未提交、推送、合并或部署；未修改线上管理员权限、真实用户关注设置或通知。临时浏览器验收服务及测试账号库在验收结束后清理；旧预览18133的可用性须重新核对，不据历史状态保证。

## 2026-11-15 平台通知、申请日历与官网附件读取（本地）

- 后续按用户反馈改为单击日期直接弹出当天详细日程及标记输入表单；保存保留弹窗，可编辑/删除当天标记。TypeScript/生产构建及本地浏览器日期点击→日程→输入保存→重开→375px→删除通过，预览18133保持运行；该端口只有隔离演示数据，非线上站点。

- 按本轮用户三项需求，在main `e543af3fb`上创建`feat/notices-calendar`。`/notices`顶部支持平台全体通知、个人首次已读时间及撤回；发布/撤回严格使用服务端管理员身份，提供本机操作员grant-admin/revoke-admin命令。未改任何线上账号权限或发布真实通知。
- 新增`/calendar`及导航：北京时间展示所有未归档申请的四类时间节点和当前阶段；每日期可保存多个私人标题/备注/颜色/完成标记，编辑删除带修订检查，刷新保留、跨账号隔离。既有两个SQLite仅新增表，不增加服务或依赖。
- 公告支持指定官方链接直读、中文编码和内嵌PDF/附件；安全直连+原生Fetch备用，逐页错误诊断，目标学校不符则排除。已实际读出用户提供的华理化工学院网页及PDF正文，准确标题为2027推免提前面试通知、发布时间2026-09-07；未调用真实模型，日期缺年仍不补造。
- 相关回归75通过/1排除（Windows缺创建符号链接权限的旧Web测试），追加跳转保护后读取器7项通过；前端12模块API类型/TypeScript/构建及7组真实本地浏览器流程通过，1440/375px复核。API检查的CRLF兼容及三处POSIX权限位断言条件已修正，历史复测记录保留。详情见[本轮报告](reports/notices-calendar-2026-11-15.md)。
- 本地实现，尚未提交/推送/合并/发布。测试仅临时合成账号/库，服务与浏览器已停，未执行真实采集、模型或发信。用户已指定发布管理员账号，待上线时按指定账号授予；不要把本地测试角色当成已开通的线上权限。后续沿现有PR→main→发布，并做合成HTTPS回归。

## 2026-11-15 申请管理本地复测

- 基于main `e543af3fb`测试applications，未修改业务代码或发布。Windows/Python3.12.14/Node24.21.0按锁文件安装依赖；使用临时合成账号/SQLite，无模型、邮件或采集调用。
- 原始专项8项为7通过、1失败：提醒逻辑断言通过后，POSIX `0600`权限断言在Windows失败。公告转申请和导师草稿衔接/隔离3项全部通过。TypeScript与生产构建通过；原始api:check报12个模块不一致，独立逐模块诊断确认仅CRLF/LF差异，规范化后内容全部匹配。
- 本机Edge无头浏览器10组真实页面操作全部通过：草稿刷新、保存、材料版本、提醒、历史另存、归档恢复、Offer比较、搜索和账号隔离；1280px/375px截图已复核，375px无整页横向溢出，无JavaScript页面异常。临时服务器/浏览器已停止，页面临时数据已清理。
- 证据与未覆盖范围见[测试报告](reports/applications-test-2026-11-15.md)。原始检查并非全绿，两个Windows检查兼容问题仍待修正；本轮不代表线上复验或整仓回归。

## 2026-11-16首页与导航调整（待用户审核合并）

- 独立工作树 `yanlu-home-refresh`，分支 `feat/home-refresh`，基于 main `e543af3fb`。
- 五组八个侧栏业务入口，相关功能收进模块内导航。首页采用申请成长进度、信息搜索与最近调研、右侧可勾选事项布局。
- 复用现有申请阶段、提醒处理/恢复及带版本校验的材料清单保存接口。进度按申请目标展示，目标选择可刷新恢复，倒计时按北京时间自然日。
- 视频面试为准备中入口。搜索带入相应表单，用户确认参数后执行。个人资料采用基本资料/经历问卷两个视图。
- 前端API类型、TypeScript、构建、新增Node6项及原申请后端8项通过，本地桌面/375px、勾选保存/撤销、搜索词带入及空账号隔离通过。截图与边界见 [本轮验收](frontend-review/home-refresh/README.md)。
- 本轮无生产变更，按最新约定由用户审核并手动合并PR。

## 2026-11-12 PR36首轮审核修订

- 按用户本轮具体要求继续feat/frontend-redesign和同一个草稿PR36；仅提交更新，用户审核并手动合入，不自动合并、发布或创建/恢复Goal。
- 工作台首页单列，业务入口统一为我的资料、导师推荐、信息搜集、面试准备、申请与进度五组，共12个页面。桌面/手机/首页共用配置；去掉首页分组slice截断与快捷图标下标依赖，沿用原路由。修复375px顶部唯一标题被隐藏。
- API类型、TypeScript、生产构建、diff空白检查通过，机械检测未报发现。桌面1280px、手机375px分别实际点击12个业务路由，顶部标题/页面h1均可见、手机抽屉跳转后关闭、无页面横向溢出。仅临时合成数据，无模型或采集调用。
- 截图、验证范围与档案状态/意向导师/面试进度三项后续任务见frontend-review/pr36/README.md。后续任务只登记、未实现；旧功能Goal不恢复。历史GitHub认证故障已通过现有gh凭据完成推送解决。


## 2026-11-10 前端文案与字号修正（本地）

- 本轮由用户明确要求修正前端，不恢复旧竞品开发或采集Goal；本聊天日常分工仍以最新用户指令的Skills库为准。
- 删除首页、登录页、宠物及业务页头的口号、励志句和重复说明；首页直接显示功能名称、本人材料和真实状态。必要的条件、错误、操作帮助保留。
- 基础按钮/导航15px，首页正文与功能入口16px，辅助文字最低14px；模块原10–13px文字提高至14px。设计规范与产品文案原则同步。
- 本机API类型一致性、TypeScript、生产构建、diff空白检查通过。临时合成账号检查桌面/375px首页、导航跳转、材料表单、宠物帮助；两页窄屏宽度均375px，无横向溢出，首页可见文字未检出低于14px。截图var/frontend-qa/copy-desktop.jpg、copy-mobile.jpg。没有模型/采集调用，不代表全模块逐屏验收。
- 前端仍为独立feat/frontend-redesign与草稿PR36，本轮未合并或部署。GitHub CLI认证401、连接器访问私有PR404，本轮git push亦因无法读取GitHub用户名失败；修改已本地提交，PR尚未同步。


## 2026-11-08 前端改版与不迷鹿本地验收

- 用户已在“信息调研”对话确认功能点击导航、温暖陪伴及悬浮宠物“不迷鹿”，并授权实施。独立工作树 `/Users/yanxianglong/Desktop/保研agent/yanlu-frontend-redesign`，分支 `feat/frontend-redesign`，基于origin/main dc3952d0b，当前与小红书恢复分支分别保存。
- 重做首页与分组导航，沿用所有功能路由，统一基础配色/控件与模块色值。首页读取本人最近材料、七天申请提醒和最近调研。共享navigation.ts保存名称、分组和当前页帮助。
- 不迷鹿使用本轮ImageGen透明PNG，打包到assets。可拖动/方向键移动、收起、隐藏和顶部唤回；保存位置与隐藏偏好。点击查看当前页帮助/本人最近调研，材料实际保存后反馈，已观察的活动任务进入终态后反馈。轻微呼吸/摆动支持减少动态效果设置。
- 本地API类型一致性、TypeScript及生产构建通过。临时示例账号实际登录、首页材料深链接、编辑保存v2和宠物反馈、两账号首页材料隔离、隐藏/刷新/唤回、375px抽屉导航及拖动通过。合成超长调研任务的轮询完成反馈、视口中部任务面板/通知边界通过，长任务已按确切ID删除。此验收未调用真实模型、小红书或云端账号。
- 独立视觉复核发现弹层/长文本越界和页脚对比度三项，修复并复核resolved。机械检测未报发现。截图和本地辅助脚本在忽略的var/frontend-qa，预览18107只绑定本机且使用临时库。DESIGN.md及.impeccable/design.json记录实际设计。
- 这是前端本机交付，尚待功能PR与云端发布。整体竞品覆盖Goal及F38等缺口继续以台账为准。


## 2026-11-08当前恢复点：简历逐条修改已交付

- 工作树`/Users/yanxianglong/Desktop/保研agent/yanlu-feature-rollout`，分支`feat/resume-revision`，PR32已合并main运行版`82d28db674cd6e4d3d090e0eca98980b52c29d71`；run42440843079全部成功，真实health已核对。后续纯文档合并以Git为准，不改变运行版。
- 新页面`/resume-review`、backend材料子模块`materials/revision`、前端`resume-review`：本人原文件提取文字导入→固定原文/画像/目标→最多12条有据建议→逐条选用/不采用/撤回/手工修订→差异汇总→目标副本或原文新版本→材料编辑/导出。未选条目保留原样；保存前不自动改材料。
- 复用原账号/画像/材料/DeepSeek JSON/Huey/导出，标准库difflib做差异，无新Key/服务/框架。新增file_origin/revision_context可选字段，原接口兼容；material_commits与正文/历史同事务，review_applies冻结选择，重复请求返回原保存版本，结果删除后不重建。源文其他窗口更新会拒绝覆盖，可另存或分析最新版。
- 真实HTTPS完整链路已过：合成CV原件上传/导入/快照→实际Huey/worker→1次DeepSeek分析3470成功Token、3条建议（教育时间待补、项目职责、方法意向）→选择/撤回/手改→v2保存/原v1不变→其他编辑v3后重放仍返回v2→旧源拒绝覆盖/另存v1副本→导出、原文件不变、双账号隔离。未生成数值、未把入学年填入本科时间，当前样本保留未开展访谈状态；不是普遍语义准确或全学科质量验收。
- 证据：忽略var/deployment/review-https-model-report.json、review-cloud-smoke-model.json、review-cleanup-check.json、review-live-health.json、review-main-publish.log；服务器私有resume-review-smoke-model.out/.err保留。默认Actions回归seeded_results=true且0模型；真实报告false，不能混用。
- CI完整390项、前端API/类型/构建及Node3项通过；本机389项初验，追加否定/计划不能支持完成断言后review8项通过。合成UI从导入、选用拒绝撤回、手改、副本v1/原文v2、来源标记、刷新到375px均过，截图review-desktop.jpg/review-mobile.jpg只为合成UI。UI12901已停、tab8关闭/completion_summary完成，所有本轮模型与观察句柄终态，不重跑旧helper。
- 测试账号、任务/冻结请求、原简历/版本、派生材料/文件/画像及两类材料回执均按确切owner清理；额外只读核对原任务/提交请求/原材料及版本/测试账号均0，review-cleanup-check.json通过。真实账号密码、其他数据保持，注册关闭。本批只有1次模型3470成功Token，无需索已有Key或Tavily。
- 检查边界：按非空行定位，最多160条/40000字，手选最多30条；每次最多12条建议，不代表所有原文已逐条完整审查。引用存在、新数字、明确成果/贡献/资格/否定、部分方法意向/入学年做窄范围检查，不判全部事实或跨项目语义正确。手工文字仅本人确认，单独标记；不自动更新画像，无精细简历排版/一页模板/自动投递。
- **整体竞品功能Goal仍active**，F05院校定位、F06/F35可执行准备规划/训练跟踪、资料库/语音视频/网申及F38通用效果评测等仍有缺口，F39重设计后置。下一批按当前台账继续核心网页功能，复用已建模块；不能把本批或累计若干批等同全部完成。旧研究树与未提交资料保留，不恢复旧Skill采集，不发送导师消息/提交真实申请/购买服务。

## 2026-11-08当前恢复点：导师联系准备已交付

- 工作树`/Users/yanxianglong/Desktop/保研agent/yanlu-feature-rollout`，当前分支`feat/mentor-outreach`。PR27基础、PR28完整作者元数据、PR29简短信式/测试清理、PR30方法意向升格检查均已合并。真实运行版`403579b7854c741fbce7ea7cefffe67c89381bb0`，main run42437315435检查与发布全部成功，公网health已核对。后续纯文档合并以Git为准，不改变运行版。
- 新网页`/mentor-outreach`，代码`backend/src/baoyan/modules/mentor_matching/outreach`，前端`modules/mentor-outreach`。已有导师候选→固定导师/画像/原官网→公开论文搜索/读取及arXiv Atom完整作者→本人核对→复用材料库生成/编辑→指定版本转新或已有同校申请联系/清单。无新服务器/Key/框架，不发送邮件。
- 复用现有DeepSeek Search/Fetch、JSON传输、Huey与账号/材料/申请版本。公开检索只含导师/院校/论文关键词，模型分析用指定画像；新增mentor_research角色和mentor_context元数据，原材料请求兼容，applications.bind_context提取复用。方法意向邻近能力措辞而无对应本人自述时，最多一次模型修正，仍不符拒绝保存；这是窄范围已知错误检查，不是全面事实验证。
- 真实HTTPS完整链路在PR28版已过：公开清华刘知远官网入口1读取，准备接口1搜索/2网页读取/1官方Atom元数据/1分析，材料生成1次；共2模型11530成功Token。完整作者、摘要、引用、固定画像、草稿幂等、编辑v2但固定v1转申请、再次追加v2及跨账号隔离通过。默认CI回归不用模型，seeded_results=true，不与真实测试混淆。
- 真实写作单步在PR30运行版用同一份已存Evidence验证，仅call_model，不再重做通过的搜索/申请：1模型3500Token、463字，通过格式、零附件、无审计说明及方法升格检查。人工复核未见“熟悉编程”的已知错误；“我目前只接受相关方法的训练”仍有意愿/已受训练歧义，作为F38/F20后续人工核对项保留，不声称全部语义准确、可自动发送。拟2028入学保留，未声称已通读论文或已开展访谈。
- 本批全部实际模型：首轮作者缺失1次6431Token（验收失败，未出真实邮件）＋完整HTTP2次11530＋信式探针1次3414（形式过、能力措辞复核失败）＋最终单步1次3500，共5次/24875成功返回Token。成功Token不推断全部计费。首轮与中间错误样本保留，不能只报最后一轮。
- 证据在忽略的var/deployment：outreach-https-model-report.json（完整链路）、outreach-quality-report.json（最终单步）、outreach-cloud-smoke-before-arxiv-fix.json与outreach-preparation-first.json（首轮）、outreach-quality-before-capability-guard.json与outreach-quality-format-only-report.json（中间）、outreach-cleanup-check.json、outreach-temporary-cleanup.json、outreach-claims-live-health.json。服务器私有.out/.err保留。
- 最新CI完整382项、前端API/类型/构建及Node3项通过；本机完整375项初验，后续相关22项通过。合成浏览器验候选带入→论文→草稿→材料库直达编辑v2→固定v2申请联系/清单→刷新及375px，截图var/frontend-qa/outreach-desktop.jpg、outreach-mobile.jpg只证明合成UI。UI7557已停、tab7关闭/completion_summary已完成；本轮模型与所有CI/观察句柄终态，不恢复旧UI或重跑旧付费helper。
- 测试账号/准备/导师/材料/申请/画像已精确清理；另按原准备ID、证据、要求和每条请求ID重算指纹，确认用户已删后精确移除残留1条generation receipt，其余数据未动。未来smoke清理已修。服务器临时outreach-quality-probe.py与arxiv-metadata-probe.xml已删。旧helper依赖已删文件，不应重跑。
- 来源局限：作者同名/机构仍需本人核对，元数据/摘要/节选不等于全文；仅有年份不能保证滚动36个月，arXiv提交/更新不等于正式发表；标题去重未实现完整DOI/预印本消歧。现有SDK不发送邮件，联系记录为draft。其余事实、资格、方法与日期措辞仍需核对。
- **整体竞品功能Goal仍active**，不能以本批或此前批次冒充全市场完成。下一批可继续F20按目标逐条修改/差异确认/保留原文和事实来源，并结合上述反例完善F38；院校定位、资料库、语音视频、网申辅助、训练追踪等仍有缺口，F39重设计后置。旧研究树及全部未提交资料保留，不恢复旧Skill采集，不索Tavily/已有Key，不改真实账号密码，不实际发信/提交真实申请/购买服务。

## 2026-11-08当前恢复点：图文与扫描件已交付

- 工作树`/Users/yanxianglong/Desktop/保研agent/yanlu-feature-rollout`，分支`feat/vision-reading`的功能基线为main `01d1c017c6a7450d85eda15b78195b8c298daf70`，后续纯文档合并以实际Git为准。PR25已合并，run42427424838检查和发布全部成功，公网HTTPS health已核对相同运行SHA。后续纯文档合并不会改变此运行版。
- reading模块及`/reading`已上线。材料PDF/PNG/JPEG/WebP/GIF和本人已有小红书采集图片→选择页图→原图预览/逐项转写/不确定性→人工核对修订→带输入引文整理→新TXT材料库。复用同一DeepSeek Key、Pillow/PDFium、现有Cookie/材料库/Huey；无需Tavily或新视觉API，不重做旧接口探针。
- 真实HTTPS检查已通过：1张合成PNG、1份无文字层PDF、1次文字整理，以及C14公开笔记3张图片（先图1，再同一任务选择图2/3）。实际6次模型调用、4922成功返回Token，不含更早347Token接口探针。合成样本正确保留2027-07-02 17:30截止、2028入学及“尚未开展访谈”；原始转写和人工修订分离、导出幂等、原文件不变、刷新和账号隔离通过。只是有限样本，不代表低清图/表格/跨学科语义质量已全面验证。
- 证据：忽略的var/deployment/reading-https-model-report.json、reading-c14-images23-report.json、reading-cleanup-check.json、reading-live-health.json；服务器私有.out/.err保留。默认Actions reading检查不调用模型，报告seeded_results=true；真实--model报告false，不混用两者。
- CI完整369项、前端API/类型/构建及Node3项通过；本机首次完整368项和最终reading模块11项通过。合成浏览器验扫描PDF→预览→修订→引用整理→材料库→刷新/375px、XHS原来源自动带入。截图var/frontend-qa/reading-desktop.jpg、reading-mobile.jpg只是合成UI证据。UI进程4625已停止；付费检查均终态，测试账号/任务/材料已精确清理，临时服务器来源JSON和helper已移除。不要重跑旧验收helper或重复付费检查。
- 边界：每次1–8项、编号1–80、原文件5MiB、图像24M像素、PDF最多80页；每项最多2次尝试、整理3次，已成功页复用。预览和识别可能缩小/分块；摘要只验证引用存在，不保证推断正确。原小红书采集快照的images_read保持原值，识别单独成记录；没有自动读取所有新笔记图片、摘要历史、音视频或全网覆盖。
- C14正文和3图均已读取，确认其展示的是海外导师搜索/资助/截止信息及邮件定制流程；未试用竞品产品、不复制海外资格规则。图片补证已同步feature-coverage和Goal文档；国内下一批可继续导师报告/论文证据→套磁草稿/联系记录、简历条目修订、院校定位等现有缺口，F39整站重设计后置。
- **竞品覆盖Goal仍active**，不能以本批或此前五批冒充全部完成。旧Skill原文采集Goal已清除，不恢复；旧研究树与所有未提交资料保留。后续先选台账缺口交付真实网页功能，未获具体授权不发导师邮件、不提交真实申请、不购买服务。现有用户账号密码保留，注册仍关闭。

## 2026-11-08前批恢复记录（历史，当前以上方为准）

- 当前工作树`/Users/yanxianglong/Desktop/保研agent/yanlu-feature-rollout`，分支`feat/vision-reading`，基于已发布main `0a1dd651449625e6a582e9fcbfe4c14f9ee39375`。旧研究树及未提交资料保持不动，不恢复Skill原文采集。
- 全部竞品功能覆盖Goal仍active，范围见feature-coverage的F01–F39，F39重设计后置。不能以材料/导师/面试/申请/公告五批冒充全部完成。
- 已交付：原账号、画像、小红书；材料PR14/15；导师原生联网发现PR16；文字面试PR18/19；申请工作台PR21；官方公告PR23。所有公开注册仍关闭，使用现有团队账号。
- 当前真实运行版0a1dd6514，main run42422805943全部成功，公开health已核对。默认发布回归覆盖画像、材料、导师、面试、申请、公告隔离，默认公告回归不调用模型。
- 公告实际HTTPS到期订阅闭环已通过：本轮合成订阅由到期派发→实际Huey→当前worker→1搜索/2官网读取/2模型/13040成功Token→2条交大2027通知保存；原话、版本变化、源/任务/订阅/确认后转申请及双账号隔离通过。测试订阅在派发后已暂停，最终合成账号和所有相关记录已精确清理。证据var/deployment/notices-https-model-report.json与notices-cloud-smoke-model.json，服务器私有.out也保留。
- 公告样本正确区分2027入学、2026发布，未给统一截止不补造；画像目标2028与通知2027不符会提示，匹配只参考相关兴趣/专业/路径等，不判录取资格。Profile/原文没变则跳过模型，变更有历史与未读。订阅默认关闭，最少6h，原文/引文检查不等于所有日期语义、机构和政策已核实。
- 公告代码backend/src/baoyan/modules/official_notices，前端notices；第二个网页消费者后提取共享web_sources.py，保留导师默认域名/导入。复用Huey周期任务，现有worker每5分钟检查到期订阅，认证/余额失败暂停；不新建服务或OS cron。确认后转申请，不自动改写原申请时间，不发邮件。
- 本机358项、前端API/类型/构建、原Node3项通过；合成浏览器验任务/刷新、3版历史/阶段筛选/历史标记、确认导入及来源时间、订阅启停、375px直达与无横溢出。截图var/frontend-qa/notices-desktop.png与notices-mobile.png仅为合成UI证据。所有本轮UI进程均停（先1136，因明确代码变更重启1607后也已停），所有验收句柄终态，不恢复旧测试。
- 下一批直接实现F12图文经验及F02扫描件读取。现有DeepSeek官方Vision文档确认支持图片；同一服务器Key和deepseek-flash也已用合成PNG实际成功读取日期2027-07-02 17:30、入学2028及“尚未开展访谈”，1请求/347成功Token。证据var/deployment/existing-deepseek-vision-probe.json，fixture为自制合成文字图，非真实学生数据；本机var/deployment/vision-probe.png保留，服务器临时上传图已删除。**这只是接口能力验证，OCR网页/运行模块尚未实现，不能称图文功能已上线。无需另索视觉Key或Tavily。**
- 继续其余Gap：院校定位、导师到套磁/论文、材料条目修订及日期/推荐人关系语义残余、语音/视频、网申辅助、训练追踪与质量评测等。未获具体授权不向导师发信、提交真实申请或购买服务。
- 香港Workbench与服务器配置沿用已有授权，勿混用旧上海连接，勿输出/提交凭据，勿因本机.env空重复索Key。用户未设日费用上限，必要验证直接做；仅成功Token不代表所有失败调用费用。

## 2026-11-07历史开发起点

新竞品功能开发Goal已active，旧Skill采集Goal已由用户清除。当前工作目录为`/Users/yanxianglong/Desktop/保研agent/yanlu-feature-rollout`，分支feat/materials-workbench，从origin/main a8f71b89a建立。旧研究工作树及未提交资料保留，不恢复采集。目标和验收见[competitor-rollout-goal](competitor-rollout-goal.md)。第一批材料工作台代码已实现；本机完整321项后端测试加1项新增扫描件保护检查、前端API类型/类型检查/构建通过。合成浏览器验收已验证上传、生成、版本、恢复、下载与375px布局；尚未上线或做真实模型验收。中文PDF已改为嵌入OFL字体，并用无中文语言包的Poppler渲染验证可见文字正常；下一步提交功能PR、CI及线上HTTPS/真实模型验收。用户改为优先模型自主联网或无独立Key工具，不以Tavily申请为开发前置。用户小红书笔记已经本机MCP实际读到正文并登记为C14（3张图未读），具体边界见功能台账；下方历史验证日期保持原样。

更新：2026-11-04（Asia/Shanghai）。当前事实以本页、Git和实际服务检查为准；产品决策见[product-context](product-context.md)，规则见[AGENTS](../AGENTS.md)。旧阶段细节保留于Git历史。

## 最新方向：Skill库与竞品功能覆盖（2026-11-04）

用户计划早、中、晚主动对齐，其余时间设置Goal持续开发。第一阶段先补齐已调研竞品和可迁移开源项目的功能，再迭代组织与体验；优先复用成熟代码，缺项自行实现。DeepSeek按必要功能测试使用，用户明确未设每日费用上限，余额不足再对齐充值。

本轮分支feat/skills-and-feature-baseline，从main 4f5e973建立；运行网站保持b743d00，不涉及新应用发布。新增skills/README.md、catalog.json和5个有许可证的外部Skill原文快照；项目现有6个Skill仅索引不复制。登记17个仓库入口，含1个当前404；许可证、来源版本、星数只是检查日快照，不代表效果背书。

新增docs/feature-coverage.md：覆盖用户13个入口和新增参考的首批39项功能，区分已上线、部分实现、仅收集及待补证。重写docs/roadmap.md为两条工作线与可验收批次；没有固定新的模块数量。建议下一批为基于确认画像的文字模拟面试，随后材料工作台、公告与申请进度；导师发现沿用同事分工。此顺序是执行建议，可在对齐时调整。

11个Skill的格式校验、catalog路径/摘要/许可证文件与文档链接检查通过。本轮只做库与调研计划，没有安装执行外部项目，没有新增付费模型调用，收集Skill不等于网站新增功能。原版本和LICENSE保留；未确认许可证的项目只登记，不复制。没有创建定时提醒；get_goal实际为空，用户描述的后续Goal尚未在本轮启动，不能声称正在离线持续运行。

本轮基础资料通过[PR #12](https://github.com/XIANGLONGYAN/baoyan-platform/pull/12)入库；只有资料、库和计划变更，不触发应用发布。下一轮Goal可直接采用roadmap中的文字面试目标。长期背景与预算选择已同步product-context，新增规则同步AGENTS。

## 上下文恢复检查点

2026-11-12 小红书评论分页 PR #38 增加独立的串行批次采集和逐帖续跑入口，运行见[连接器说明](../backend/src/baoyan/modules/xiaohongshu/connector/README.md#评论批次采集与续跑)。本机 WSL 复用了已有授权会话，重启后登录检查成功，但紧接着搜索返回安全验证，程序停止并保留待处理项。仍需在同一会话完成验证后复测大帖和多批运行。该入口尚未用于线上工作台。

团队内测入口为 https://yanluai.cn，注册关闭、邮件停用；真实用户用本人已设置的密码登录，不重置其密码或复制其会话。main是唯一发布入口，功能分支经PR检查后合并。PR #3仍是未确认的路线讨论稿，不混入功能发布。

2026-11-04从远端同步发现同事已合并PR #4至#9，个人档案与导师工作台已上线。已在feat/xhs-online整合最新main（caa1fc3），保留其代码、工作流、私有Node运行时和配置。小红书功能PR #10已合并为57538da，Actions run41831501263全部成功；搜索修复PR #11已合并为b743d00，最终发布[run41834001183](https://github.com/XIANGLONGYAN/baoyan-platform/actions/runs/41834001183)的verify、publish与个人档案真实回归全部成功。公网HTTPS和服务器current均核对b743d00；6个服务/timer均active，固定采集器摘要与新清单一致，MODEL_*配置与0600权限正确，真实本人账号保留。本机已同步main；此后纯文档提交不代表重新发布应用。

小红书关键词采集在2026-11-03已通过真实公网HTTPS闭环：合成账号登录→API→队列→worker→香港MCP→搜索/一篇正文→历史保存，状态succeeded。用户已明确授权本机扫码后的本项目小红书登录状态同步至其香港采集器；香港实际logged_in、搜索和正文读取通过。无需重复扫码，先实查登录状态。Cookie存在不等于登录有效。

2026-11-04用户提供DeepSeek API并授权配置。服务器已通过官方https://api.deepseek.com的models和chat/completions验证，均HTTP200，实际可用模型含deepseek-flash/deepseek-v4-pro。本轮选择deepseek-flash，MODEL_THINKING=disabled以先验证有界工具流程。密钥仅存私密配置，不记录于文档或Git。私密配置已原子安装，MODEL_PROVIDER=api，采集开关1，web/worker/MCP/mentor均active；原DEEPSEEK_*和其他配置逐项校验保留，临时密钥上传文件已删除。升级官方v2.7.0后，两条真实HTTPS闭环均succeeded、无警告：关键词采集+总结为1轮模型；自然语言调研为4轮模型，自主调用实际搜索和正文读取。各取得1篇正文，生成有效来源回答并保存到本人历史。已用合成账号在浏览器核对总结、引用、来源与启用入口，截图在var/frontend-qa/xhs-deepseek-success-20261104.png。这是小样本连通验收，不是跨学科质量评测。

已实现prepare-xhs和私有systemd服务、可选Codex适配与安装、MCP关闭阶段错误归一、DeepSeek思考模式设置及工具轮次推理上下文兼容。整合后本机完整后端313项、前端API/类型/构建和导师Node3项通过，PR及main流水线同样成功。

可选Codex本机真实调用通过，服务器原生CLI0.166.0已安装。服务器device-auth返回403，本机隔离device-auth轮询亦失败，未获得新服务器授权，未读取/复制桌面auth.json；现用DeepSeek推进，不再等待Codex授权，也不复用过期设备码。Codex仅允许关闭注册的可信团队内测，应用侧额外工具禁用，真实小红书执行仍受Python允许列表和预算控制。

## 本轮验收与后续工作

- 已整合main、提交并attach PR #10和#11；最新固定采集器为官方v2.7.0，源码d6352e5435b45ebb48fe240dc03a2bec0476bd56，双平台官方SHA256记录在upstream.json。旧v2.5.5两次已登录搜索60秒超时；新版本两条真实流程均通过，不再重复重启/扫码或让用户购买模型。
- 本机完整后端313项、前端API一致性/类型/构建、导师Node3项通过；升级固定版本后连接器/目录66项通过；GitHub PR执行同类检查。发布结果以最新run与health核对，不把根目录文档提交当作新的运行版本。
- 两条成功结果在var/deployment/xhs-web-qa-summarize-20261103.json和xhs-web-qa-research-20261103.json（沿用原验收文件名，实际执行日为11月4日）。截图var/frontend-qa/xhs-deepseek-success-20261104.png；最终服务/版本核对在var/deployment/xhs-online-final-check-20261104.json。
- 已退出合成浏览器账号，精确清理本轮1个合成账号、5个会话和5条任务及其设置链接；其余用户/任务事务内校验保留。私有state已去除密码与Cookie并标记removed_after_validation，不能重跑旧验收helper。清理后备份20261104T125803Z-39436184。
- 密钥临时上传文件和本机暂存副本已删除，只保留服务器私密配置及正常私有备份；不进Git。配置变更前备份20261104T124548Z-aa7ffb48。服务器已有MODEL_*，本机.env为空不等于线上未配置，不要再次要求用户提供API。
- 下一步按真实样本评估新闻传播、法学、社会学的相关性、年份与结论支持度；本轮只验证少量连通及来源有效性。图片OCR/视觉、评论研究、持续订阅和逐用户小红书绑定仍未实现。

## 两模块接入与发布（2026-11-03）

用户要求两个模块今晚均在网站可用，并授权沿用原DeepSeek配置。PR #4、#5已合并：原版18题与所有分支、材料提取、五项AI辅助、草稿/确认/历史/恢复，以及原版导师工作台、私有Node/LangGraph进程与Cookie身份网关均已入库。PR #6修复同版本运行复用和稳定请求指纹。线上f61ae2d发布与真实HTTPS合成验收已全部通过，Actions run41643338127：账号登录、问卷草稿/确认/幂等、DeepSeek真实学科推荐、导师真实报告、一位有据候选、同版本重开和两账号隔离成功，合成账号及记录已清理。此前d211b13的模型字段失败已由一次有预算上限的格式修正解决，未降低字段或引用校验。

PR #7同步模型修正、嵌入高度和六份汇报材料；PR #8补齐原版咨询与评价表单所需allow-forms。后者浏览器实际POST200，咨询回答841字、评价成功，图谱双端依据和比较可点击，390px无横向溢出、无脚本异常。最终应用版本b57cd96已合并并发布成功，Actions run41643996401完整通过，公开health与该提交一致；恢复时仍以Actions与health实际版本为准。

密钥仅在GitHub加密Secrets与服务器私有环境，实际旧DeepSeek密钥已检查不在任何Git跟踪文件。原注册与小红书开关保留。

已验证：后端297项、前端API一致性/类型/构建；导师网关3项含同版本复用、账号隔离和运行凭证不泄露；新增Node3项含字段修正上限和认证不重试。合成浏览器覆盖原问卷18题、v1/v2、草稿恢复、历史、PDF/DOCX、390px；导师实际页面成功呈现DeepSeek真实报告与一位有据候选，无脚本异常。五项问卷DeepSeek真实成功。原版分析首次结构失败补回形状示例；导师字段失败经受限修正后线上成功，两轮最终发布验收均通过。

规范画像与完整原答卷快照共存，schema1→2迁移；私有持久目录分别保存画像SQLite与导师FileStore/SQLite checkpoint。导师仅有南京大学两位真实样本，不代表全网覆盖或真实推荐质量已验收。Windows虚拟环境用于本机联调，完整后端检查在WSL/CI Linux执行，不混用依赖。

本机仓库D:\保研agent\baoyan-platform。验收辅助资料在忽略的var/profile-intake-qa，包含合成数据与截图；原独立项目位于C盘保研agent/baoyan-survey，不作为新的线上入口。调研报告、问题清单、交互汇报与协作教程在docs/reports，同步覆盖C盘汇报材料及原ZIP，不创建版本副本。

## 代码与运行边界

- 本机仓库 /Users/yanxianglong/Desktop/保研agent/baoyan-platform；同事Windows工作区单独维护，不能将其本机路径当作当前路径。
- frontend/为网页；backend/src/baoyan/accounts为公共账号；业务modules现有xiaohongshu、profile_intake、mentor_matching。不固定模块数，一个模块不必对应一个Agent。
- 小红书模块聚合connector、研究流程、Skill、API、存储与worker；FastAPI/Pydantic实际路由生成OpenAPI及前端类型。
- 小红书网页任务依验证后的用户身份隔离，后台共用运营者采集账号。私有MCP仅监听127.0.0.1:18060；公共Caddy代理web的127.0.0.1:18080，不暴露MCP或内部Bearer API。
- 现有来源获取正文及图片链接，不读取图片内容。模型回答只有通过本次已读来源引用校验才发布；出处存在不证明所有结论均被支持。

## 香港运维与私有数据

- 阿里云本人账号的中国香港ECS，地域cn-hongkong，实例i-j6ca134davjw5oyv3lt2；Workbench1.0.4与阿里云CLI profile均为yanluai-hk。无需另发密码或AccessKey。
- Workbench本机 /Users/yanxianglong/.local/bin/workbench，阿里云CLI /opt/homebrew/bin/aliyun。只使用香港实例；var/deployment/connection.json属于同事上海旧机，不混用、不停机或改归属。
- 代码 /srv/yanluai/releases/<SHA>，current切换；数据 /var/lib/yanluai/accounts、xhs-app、xhs-mcp；画像SQLite保存在xhs-app/profile-intake.sqlite3，mentor按实际配置持久保存，不随发布覆盖。
- 私有配置 /etc/yanluai/workbench.env 和 xhs-mcp.env，root0600。MCP Cookie和token在专用私有目录；密钥、账号资料、采集正文不入Git。
- yanluai-web、worker、xhs-mcp、mentor、Caddy与backup.timer分别运行；应用服务为无sudo的yanluai用户，系统Python3.10不替换，应用使用独立Python3.12。
- GitHub发布采用OIDC短期凭证及Workbench。只有本仓库main发布；云角色还信任历史内测分支，不能声称IAM已完全收窄。发布重启服务，并非零停机。
- /var/backups/yanluai提供同机SQLite一致性备份和workbench.env保留，每日timer；不等于异地备份或完整MCP/Codex认证备份。恢复机器可能需要重新登录。最近一次额外上线前备份20261103T065022Z-792e916e。

## 私有验收记录

- var/deployment/xhs-login-sync-2026-11-03.json、xhs-web-qa-collect-20261103.json记录真实采集验收；后者含来源正文，不提交或整段复制到公开报告。
- var/deployment/xhs-web-qa-20261103.py及其state仅用于本轮明确标注的合成账号；其中凭据不打印，验收后清理。
- var/deployment/codex-server-auth-20261103为已失败的隔离登录目录，无有效授权，不展示过期设备码；未改变桌面Codex登录。
- team-members.json、team-access-2026-10-29.md为真实账号私有元数据/说明；首次链接已过期或使用，正常登录用用户密码。
- var/repository-backups/2026-11-01-before-main-merge.bundle为已verify的Git备份，不包含忽略的运行数据。PR #2及Nov1 main发布检查/清理细节保存在Git历史。

域名已购买实名，香港网站已上线，不重复要求购买域名/服务器、注册公司或商标。品牌研路 AI，标语让你研路无碍；小鹿、成长地图和长期记忆仍是后续方向。

## 材料批次验证断点（2026-11-07）

新模块为backend/src/baoyan/modules/materials，前端对应materials；文件库、七类画像草稿、乐观版本编辑/历史及MD/TXT/DOCX/PDF/PPTX导出已有实际实现。本机原313项及新增8项合计321项全部通过；随后新增1项扫描件不得假装已读的检查通过。API类型、typecheck、build通过。浏览器合成验收验证上传、版本1→2→恢复旧稿保存3、私有未保存稿切页/刷新恢复、真实PDF下载和375px无页面横向溢出。模型为合成适配，尚未当作真实模型验收；截图在忽略的var/frontend-qa/materials-desktop.png与materials-mobile.png。PDF曾发现外部中文语言包依赖，现已嵌入OFL字体并经Poppler渲染确认，wheel包含字体和许可。准备提交功能PR并经检查后合并main发布，发布后运行scripts/check_materials.py和--model实际闭环。

DeepSeek原生Search / Fetch已用服务器既有Key真实HTTP200连通，无需用户另开Tavily；目前这只是接口连通，跨校导师页面还没扩充，不声明已全网推荐。待材料发布后直接接原生工具到导师发现，再推进模拟面试与其他台账。

## 材料首版发布与内容审校（2026-11-07）

PR #14已合并，公开HTTPS与服务器运行版本为cdd8f20e5255f02922ee10a28a4d45097d5e832e；发布run42385086477全部成功，含画像和材料真实HTTPS回归。手动check_materials.py --model也通过，真实8次模型调用和8次回放复用、5MiB原文件、五种实际导出和两账号隔离均通过；合成账号/文件/稿件已按脚本清理。证据保存在var/deployment/materials-cloud-smoke.json。

人工审校同批文案发现申请入学年被写成本科入学年、方法偏好被写成已有能力、推免资格被写成学历状态；不能以HTTP与格式通过宣称内容正确。当前修复分支fix/materials-profile-semantics，给事实增加中文语义角色与精确路径，并区分新旧生成版本；本机材料9项与前端生成/类型/构建通过，等待PR及修后真实模型复测。其后优先直接接DeepSeek原生Search/Fetch到导师工作流，不要求Tavily，不恢复旧采集。

## 语义修正复测与下一功能（持续更新）

PR15已发布为e5e52671ed454c17899f3718acdbf44ed7a4b1f3，main run42387802561成功。再次真实8份合成稿的HTTPS/格式/源文件/隔离检查通过；本科入学年与目标入学年、推免资格与学历、方法偏好与能力的主要混淆改善。人工审校仍看到个别“目标入学年写成申请提交年”及推荐人/目标导师关系混淆，不宣称内容语义全面正确；这些仍列入F20/F38后续结构化渲染和质量回归。生成物保持待本人核对，不自动提交或发信。证据保留在var/deployment/materials-cloud-smoke-v11.json，与原v1不混淆。

当前分支feat/mentor-native-discovery，下一步实际开发原生DeepSeek工具驱动的联网导师发现。保持原两样本Node工作流不变；按用户隔离后台作业、保存来源、工具调用和结果，网页接入后真实检索验证，不要求Tavily。

导师发现开发断点：discovery.py/API/工具循环、现有Huey队列接入和网页已实现；本机328项后端通过，追加预算/运行取消检查后7项导师检查通过待总回归；前端实际类型、构建通过，合成浏览器验证新建、报告、快照、刷新恢复、375px根无横向溢出。合成UI不算真实检索。预发布原生模型隔离测试正在跑，结果var/deployment/discovery-preflight-result.json；正式PR、发布与HTTPS验收仍待做。

导师PR16：https://github.com/XIANGLONGYAN/baoyan-platform/pull/16，已attach，功能提交8a73ea1a1。最新本机329项、Node3项、前端API/类型/构建通过；隔离服务器原生真实检索succeeded，4模型请求/4搜索/3读取，25501成功Token，得到北大佟新、东华顾楚丹、交大黄晖3位候选。该样本不代表线上HTTPS已验收或覆盖完整；本轮改善总述计数、明确当前日期并把邮箱依据限在候选身份来源。原始报告在var/deployment/discovery-preflight-job.json，不含私密Key；官方邮箱是公开页面原文。待PR检查、合并、发布、check_mentor_discovery.py --model及台账更新。

## 导师发现线上验收（2026-11-08）

PR16发布为579654e2a，main run42392715004的verify/publish及画像、材料回归均成功；实际HTTPS模型闭环succeeded，4次模型请求、3次搜索、5次读取、28366成功Token，形成交大黄晖、中山许怡、华中师大魏海涛3位有据候选。一次有限检索不代表全部覆盖或招生情况真实确认；模型已标魏海涛页面职称/经历表述不一致，仍须人工核对。画像版本、任务幂等、源快照、历史、两账号隔离和未登录拒绝均通过，临时账号与记录已清理。原两样本工作台和XHS队列兼容保留。

当前已切feat/text-interview（基于该main），只同步了最新文档与验证断点，尚未写面试功能；不得称模拟面试可用。下一轮直接开始F27–F30代码与网页闭环，不再重复导师检索连通测试或新开调研/Skill收集。共享队列现放xiaohongshu/queue.py，后续第三个真实消费者出现时可小幅提取公共装配，保持旧Huey序列化ID。

## 文字面试开发断点（2026-11-08，当前尚未发布）

当前feat/text-interview基于main 1c3de6471，运行版仍579654e2a。已实际写入backend/modules/interview的schema/SQLite命令与会话/API/模型逐轮流程，网页/interview及导航/首页/类型生成已接入。模型JSON传输从材料模块提取baoyan/model_api.py，真实第三消费者出现后将Huey装配提取baoyan/jobs.py，保留小红书旧导入和序列化ID；现有worker新增面试恢复。均未发布，不能报线上可用。

完整335项本机后端、前端API/类型/构建通过；6项面试行为覆盖多轮/重复提交/原答保存/假引文拒绝/重试上限/暂停与结束/重启恢复/快照/跨用户及实际Huey执行。合成浏览器已验证两题回答→反馈与追问→复盘、暂停/恢复、刷新草稿、固定材料、复盘跳转、重练预填；375px根无横向溢出，截图var/frontend-qa/interview-desktop.png与interview-mobile.png。UI用了合成模型，不能当真模型证据。临时本机服务session67279、PID93693当前仍运行，用完停本轮进程。

服务器隔离真实预检：科研专项完成2题/3模型请求、8470成功Token；英文首题成功，第一份回答的反馈未通过MODEL_INVALID_RESULT，已保存回答，尚未通过整轮。原始报告var/deployment/interview-preflight-result.json，解析sessions.json（完整文件名interview-preflight-sessions.json）。诊断仅用这份合成英文上下文，wrapper在私有隔离测试捕获schema错误，不向真实业务日志添加原输出；当前运行句柄94005，报告interview-diagnostic-result.json，先检查同句柄终态再决定下一步，不能盲目重跑。第一次隔离导入因root umask077使提取目录不可读而失败，已在临时树赋予服务用户所有权，后续预检实际模型正常；未改线上包或权限。

已新增scripts/check_interview.py：默认合成账号隔离检查无模型；--model --track research|english做真实HTTPS三步练习，验证材料快照、暂停恢复、重复请求不重复调用、引文、复盘和跨用户，精确清理合成数据。尚未上传运行或加发布回归。下一步定位英文格式失败→必要修正及真模型验证→补README/台账→PR/CI/合并发布→真实HTTPS，并继续完整Goal其他缺口。不要回到Skill采集或重做导师连通验证。

英文诊断94005已exit0；同一合成英文原答再次调用通过schema与引文校验（2795成功Token），未复现首次格式错误，不能声称已找到具体根因。已将顶层null字段、评分整数及枚举不翻译的要求明确写入提示。运行端仍保留严格拒绝和显式重试，不添加自动付费修复。后续完整英文闭环仍须HTTPS验收。私有诊断文件interview-diagnostic-data.json保留，模型原始值不加入生产日志。

本机临时面试UI进程93693已停止（只停本轮进程），不要为恢复上下文重启。已加入默认不付费的导师/面试HTTPS发布回归。当前英文诊断终态与原始失败均保留；最终提示新增明确顶层字段、整数及固定枚举，但根因未证实，不宣称彻底消除模型格式偶发失败。

## 面试PR18发布后严格模型输出修正（仍待整轮验收）

PR18已发布为b818d6c450914c2edbc595f396c961379a177ac2，main run42405768565及默认画像/材料/导师/面试隔离回归成功。实际research HTTPS到最后一题时出现MODEL_INVALID_RESULT，未完成验收；完整合成失败会话已保存var/deployment/interview-research-failed-session.json，脚本已清理合成账号。不能以发布成功称面试闭环验收已通过。

修复分支fix/interview-turn-contracts：按首题、追问、最后一题+复盘、提前结束只复盘定义四种严格输出模型。第一次隔离严格契约预检中科研最后一题通过，但英文最后一题仍失败；本次保留的安全合成原输出明确为feedback=null、report对象，说明模型把最后一题等同“只写复盘”。因此将模型operation改为first_question/review_answer_and_follow_up/review_last_answer_and_report/report_only，每次只给当前操作说明，去掉易混淆的通用final_turn布尔字段及四种步骤混在一起的说明；保留严格逐题反馈要求，不接受省略反馈以通过检查。原失败具体字段未获保存的其他个案仍不能据此逐一断定。

当前真实v2预检句柄17229（上传后运行），结果var/deployment/interview-contract-preflight-v2-result.json；要先检查此句柄状态，不盲目重启。目标是重放失败科研最后一步并新跑英文完整2题，之后PR/发布并重跑research、english真实HTTPS。前一严格契约预检结果interview-contract-preflight-data.json（包含合成raw诊断；不是生产日志）。本机最近完整339项/API通过，随后新增实际失败“仅报告不能替代最后一题反馈”的回归，待执行。整个Goal仍active，不把该批或材料/导师三批当全部完成。

修正v2预检17229已成功：原失败科研最后一步在保留原答上下文下返回最后一题反馈+报告（3846成功Token）；英文整轮2题完成，3次模型请求、9073成功Token，最后一题反馈及原答引文齐全。记录在interview-contract-preflight-v2-data.json，4份输出均无schema错误。新增失败用例后11项面试行为通过；准备PR修正后部署并正式重测HTTPS，不能把隔离预检当上线验收。

## 申请工作台开发断点（2026-11-08，尚未发布）

当前feat/application-workspace基于main ecfaeb57a，运行版仍894a7c32f。新增applications模块实际Pydantic/SQLite/API、网页/applications及首页导航，覆盖申请项目/阶段、按材料版本关联、按北京时间的截止/面试/跟进/Offer提醒、知晓恢复、归档、版本核对保存、手工联系记录和2～6份Offer比较。没有模型调用、发邮件、代提交网申或自动公告采集；整Goal仍active。

本机完整348项后端通过、前端生成类型/类型/构建通过，另加强旧材料按revision导出断言。发现旧网页边界只接受XHS的limit参数，已改为从真实OpenAPI读取声明参数，拒绝未知参数和重复标量、允许声明数组；不依赖FastAPI新版本内部lazy-router类型。实际Cookie与归属测试包含分页、时间必需时区、提醒日期变化、版本/幂等、Offer比较、跨账号材料拒绝等。

合成浏览器验证：新建申请及2026-11-09 18:00截止提醒；日期2027-07-01 23:59保存无偏移、草稿刷新恢复、材料固定v1、联系记录；项目v1→v2→旧v1载入保存v3→归档v4→恢复v5；提醒知晓/恢复；2份Offer表；375px根scrollWidth=375，对比表局部滚动、搜索参数直达后焦点移到详情。截图var/frontend-qa/applications-desktop.png及applications-mobile.png；本次未用模型，不把合成学校当实际招生。临时UI PID97163已停止，无需重启。

新增Windows tzdata条件依赖，uv.lock已更新，macOS/Linux使用系统IANA库。新增scripts/check_applications.py（无模型）并加入发布回归，尚未线上运行。下一步补检查结果后提交PR，经CI合并发布并实际HTTPS验收；不要提前标记上线。当前前端小改补齐输入name/自动填充设置，并增加显式改用新材料版本按钮，行为复检句柄44142待取终态；frontend构建后需最终确认。所有原研究资料工作树保持未动。

## 申请工作台发布验收（2026-11-08）

PR21已合并并发布dc7b3ff27，run42415285002的verify/publish及五类真实HTTPS回归均通过。新增check_applications.py执行两账号完整流程，6版历史、绑定材料v1而原文档更新v2、时区与提醒、归档恢复、Offer并列与跨账号拒绝均通过，模型调用0。旧材料export/txt?revision=1也实际返回原版本。合成记录已清理，仅保留私有验收证明。完整本机348项与前端检查通过；后续改动以新的验证为准，不重复既有验收充作新进展。

## 官方公告开发断点（2026-11-08，尚未发布）

当前feat/official-notices基于main f21e8e51b，线上仍dc7b3ff27。已写官方公告模块：公开院校/学科/入学年搜索及逐页提取、正文快照/年份与日期引文校验、阶段筛选、账号+URL去重/版本/未读、明确核对后转申请。新增默认关闭的有界订阅，复用Huey周期调度，每5分钟派发到期任务，至少6小时一周期；认证/额度失败暂停，重复派发与重启恢复有检查。第二个网页消费者出现后提取web_sources.py，保留导师默认域名与导入；现有worker启用周期检查，未新增服务。

当前本机完整354项已通过（追加3项订阅/筛选/周期行为与1项日期起止回归后，需最终完整检查），最新针对性10项结果待取句柄96172；前端API/类型/构建通过。真实服务器隔离预检succeeded：1搜索/2读取/2模型、12239成功Token，取得交大2027推免总办法及专业目录，发布时间2026，未给统一截止则保持null；原文与结果在var/deployment/notices-preflight-data.json。这是隔离预检，不是线上HTTPS验收。

合成浏览器已验任务提交与刷新、3版历史/旧版不可导入、阶段筛选、旧截止历史标记、完整原话快照、勾选后转申请且来源/时间保留、订阅默认关闭与启用后次日时间/再暂停；375px根无横溢出，加载后自动定位详情。截图var/frontend-qa/notices-desktop.png与notices-mobile.png（合成资料，不是实际学校样本）。导入弹窗内容较长需滚动，已实际确认保存成功；不因一次工具越界点击而虚称失败。局部UI进程先1136，因新增后端阶段筛选而确切重启为1607，现1607已停，不恢复旧UI服务。

已写scripts/check_notices.py：默认无模型的合成源/双账号HTTPS版本、确认导入和隔离；--model用本轮合成订阅一次真实到期派发，经当前队列/worker执行搜索/模型，马上暂停后续周期。默认发布回归已加入该脚本，但尚未部署。下一步完成必要检查并PR/发布，随后真实--model订阅闭环；不重复旧导师/面试连通测试，不回Skill采集。整体Goal仍active，其他台账不缩减。

公告最终提交前检查：完整358项、9类前端API一致性/类型/构建、原导师Node3项通过。新增真实Huey周期读取验证（每5分钟）及认证失败暂停提升修订号、阶段/未知年份不改写旧记录、起始日期不是截止、时间区间用结束日期；未降低日期或引文校验。UI历史页不能导入当前申请、导入弹窗冻结核对版本并保存成功、订阅次日再查/暂停已验。当前待PR发布与真实HTTPS订阅链路。

## 官方公告发布验收（2026-11-08）

PR23发布0a1dd6514，run42422805943及默认公告无模型HTTPS检查成功。明确--model合成到期订阅完整链路成功，1搜索/2读取/2模型，13040成功Token，2条交大2027推免通知，2026发布时间、无统一截止保持未知、本人目标2028不符提示正确。后续周期已暂停，账号/任务/通知/订阅/导入申请/画像精确清理。测试支持有限样本链路和隔离，不作全网覆盖或语义准确性保证。实际Vision接口也以1次合成字图验证成功，尚未产品化，下一批直接做图文和扫描件。

### 导师准备定向验收方式（历史，已完成）

var/deployment/outreach-quality-probe.py已上传服务器/var/lib/yanluai/outreach-quality-probe.py；只读上轮服务器outreach-smoke-model.out中的真实HTTPS成功报告，复用同一合成学生/真实论文的Evidence与requirements，通过**新发布代码**的call_model测试写作指南。var/deployment/run-outreach-quality.py执行并重定向outreach-quality.out/.err，只有1次模型，结果不另作完整HTTPS验收。仅在health明确为7df899d6e1b88a430f90b665f80cffc6b6f5e737后运行该单步探针。不要重跑run-outreach-cloud-smoke.py的检索分析。

已检查并精确移除原成功测试留下的1条材料生成回执：重新计算已知准备ID/原要求/导师Evidence与每条请求ID的指纹，只删除指纹完全匹配且用户已删除的该条；证据outreach-cleanup-check.json，用户/准备/导师/材料/申请/画像均清理。PR29同时修正未来smoke的generation receipts清理。最终还需删除服务器quality-probe.py和arxiv-metadata-probe.xml，私有.out证据保留。

### 语义修复开发记录（历史，已发布）

PR29已发布7df899d6e，run42436097107成功，health匹配。定向call_model格式检查通过，1调用3414成功Token、332字，无审计段落/零附件宣称；但人工复核发现“可接受编程与算法”仍被写成“较为熟悉”，不能称语义已通过。原结果归档outreach-quality-before-capability-guard.json及outreach-quality-format-only-report.json。当前本批4次模型21375成功Token（含首轮失败）。

已写materials/claims.py按方法意向与能力措辞及本人自述做窄范围检查，outreach若命中最多一次模型修正，仍命中拒绝保存并返回MODEL_UNSUPPORTED_CAPABILITY；不宣称全语义审查。新增3项角色/否定/一次修正检查，相关材料/导师/arXiv22项通过。质量探针已加同一检查和失败用量输出；修复head31207ae529ee91b93d5057b8ac5dd3f26b26fc8a已提交PR30并attach，CI run42437051217已成功382项，PR30已合并main403579b7854c741fbce7ea7cefffe67c89381bb0，发布run42437315435进行中（日志outreach-claims-main-publish-watch.log）。下一步等发布及health明确403579b785→只跑run-outreach-quality.py（最多2模型请求，非重做检索），再人工检查正文、同步交付文档与清理临时文件。质量probe.py已更新上传，现运行7df版尚无claims模块，不可提前执行。当前仅保存文档进度。


## 2026-11-16小红书回放与方向图谱

100导师混合模型本地实验完成，152篇不同帖子、1015条次采样评论，415次外层调用及1次人工安全验证恢复。另有30导师同输入缓存回放。形成独立研究方向初分与Obsidian双链/Canvas原型，覆盖130位导师。代码、验证口径和入口见[xhs-replay-evaluation.md](xhs-replay-evaluation.md)。真实原文、模型输出、人工候选、配置和运行缓存保存在私有E盘资产目录，人工事实金标待确认。

完整后端491项通过。展示昵称、楼主和父子关系从原始证据恢复；父节点被过滤的4条回复已通过实际HTML脚本的DOM逻辑回归验证。浏览器视觉验收及截图待补。工作流和图谱当前为本地研究工具，网站接口接入另行开发验收。PR #38功能分支补交，等待管理员复审和合入。


2026-11-16同步原PR远端a06b75323并保留双方文档记录后，完整后端494项通过，当前功能分支已包含最新main。用户将补充知识图谱实际截图，截图及浏览器视觉验收仍待补充。
## 微信与 QQ 订阅后端待审核

独立 stdio MCP 提供个人订阅、微信内容导入与增量收件箱查询。QQ 签名回调按群授权生成提醒。专项测试覆盖本地 MCP 会话、公众号 HTML 样例与签名模拟事件、群授权撤销、心跳和并发重复投递；CI 显式安装消息来源依赖。真实平台联调待完成。入口见 [模块说明](../backend/src/baoyan/modules/message_sources/README.md)。
