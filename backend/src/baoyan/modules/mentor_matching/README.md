# 导师匹配

入口 `/mentor-matching`。按当前Cookie账号读取已确认画像版本，Python网关保管原工作流运行凭证；浏览器只获得账号绑定的公开运行ID。原版前端、两位导师证据、LangGraph工作流、图谱比较、咨询和反馈迁入本模块。

后端Python API在 `api.py`，Node私有运行位于 `node/`，仅监听127.0.0.1:18787；内部认证从服务器账号密钥派生，不进入浏览器。Node保留原版checkpoint和FileStore；数据写入MENTOR_DATA_DIR，生产为 `/var/lib/yanluai/mentor`。CI按锁文件构建依赖并随发布打包Linux Node运行时，systemd单独启动。引入此私有进程是为复用已验证的原工作流，后续是否迁入Python应单独评估。

POST `/web-api/mentor-matching/start` 只接受profile_revision，不接收客户端画像；GET `/runs/{id}`及咨询／评分／重试均按当前账号检查运行归属。同一账号同一版本复用运行，不自动重复付费。

当前仅两位真实导师样本，不宣称跨校全网覆盖；研究契合与能力准备参考不等于录取概率、名额或培养体验。

本地真实DeepSeek推荐已完成并得到有据候选。前端类型检查和构建通过；网关新增检查验证账号归属与运行凭证不泄露。云端可用性以发布后实际运行结果为准。

模型字段校验失败时仅追加一次格式修正调用，两次都计入DAILY_AI_CALL_LIMIT；认证、余额与网络错误不自动重发。保留严格字段和引用检查。供应商账单才是实际费用依据，失败响应可能未计入报告成功Token统计。新增Node模拟网络测试覆盖修正成功、修正上限和认证失败不重试。

## 联网找导师（原生 DeepSeek Search / Fetch）

2026-11-28：匹配比较支持两种输入：选择确认画像，或不使用画像、直接填写一段研究需求。`DiscoveryRequest.profile_revision` 可为 null；此时必须有非空 question，后端不读取画像、不保存画像快照、不向模型发送画像事实。模型负责关键词规划、官网搜索与读取、候选及研究契合解释；数据库仅核对姓名/学校/院系唯一身份并将已入库候选置前，不参与规则推荐。未核对到唯一库内身份的候选简洁显示解释与已读官网链接，更多证据和后续准备可展开。`/mentor-library/matching` 旧入口转向 `/mentor-discovery`，页面不再提供“请求模型辅助解释”。

新增入口 `/mentor-discovery`，与上述两样本工作台共存。`discovery_api.py`提供账号接口，`discovery.py`保存每个账号的任务、固定画像快照和过程，`discovery_engine.py`执行只读工具循环。网页对应`frontend/src/modules/mentor-discovery`；实际Pydantic接口生成前端类型。

使用[DeepSeek官方Search / Fetch](https://api-docs.deepseek.com/guides/search/)，复用已有官方`MODEL_API_BASE=https://api.deepseek.com/v1`及`MODEL_API_KEY/MODEL_NAME`，或`DEEPSEEK_API_KEY/DEEPSEEK_MODEL`。无需Tavily，无新账号；搜索、读取与模型分别计费，以供应商账单为准。能力状态仅检查配置，不证明实时连通。

模型先按公开研究目标自主搜索、选择已发现链接、读取正文，再对照确认画像形成报告；不把本人院校、排名、邮箱等完整画像放进关键词规划上下文，用户目标栏应只填公开研究目标。最终匹配会使用确认画像。网站文本是资料，不授予任何执行权限；工具仅`search_web`与`read_page`，不能发信或提交申请。域名目前限`edu.cn/ac.cn/cas.cn`，因此部分使用其他域名的国内机构尚不覆盖。

任务落在现有私有数据目录`mentor-discovery.sqlite3`，复用现有Huey worker及队列，保留原小红书任务序列化ID。当前单线程串行处理小红书与导师任务，长查找可能让其他任务排队；不新增服务。每用户最多2个活动任务、全站20个；同一request_id重复请求返回原任务，不重复计费。服务器重启把运行中任务标中断，不自动重发付费调用。取消等待当前请求返回，保留已读网页；手动继续复用检查点，未知是否完成的外部请求可能再次计费，已计入尝试次数。

默认最多4次搜索、6次网页读取；可调整至6/10。最多3轮工具规划、累计5次模型尝试、7分钟执行时间；所有尝试在调用前记账。每页读取前18000字符，显示截断与读取时间，保存完整返回正文的SHA256以及本次读取片段。搜索摘要不作为引用；读取入口只接受已发现链接的编号。网页可能失效或受限，无结果时保留实际过程，不补造导师。

候选身份引用需在已读片段中找到姓名和学校，研究引用也须存在；删除不存在的本人事实编号及无已读原文依据的邮箱。该检查仅证明引用存在，不能保证逐句推理、同名消歧、院系归属或时效正确；当年招生、名额与指导体验始终待核实，不输出录取概率。报告尚未自动转入材料工作台的套磁流程，后续衔接需保留来源与画像版本。

验证：`uv run --project backend --extra api --extra model --frozen pytest backend/tests/test_mentor_discovery.py`覆盖工具循环、预算、取消/恢复、引用过滤、原生请求和真实Cookie用户隔离；`scripts/check_mentor_discovery.py`在现有服务器做合成账号HTTPS验证，默认不付费，`--model --discipline sociology|cs`实际运行一份查找。当前发布/真实检索状态以`docs/project-state.md`记录为准。

导师发现后的论文核对、套磁草稿和联系记录衔接位于[outreach](outreach/README.md)，网页`/mentor-outreach`；实际上线范围以project-state为准。

## 私人意向导师（本批待审核）

新增模块内入口 `/mentor-intents`：从联网候选保存固定依据、画像和私人选择，支持备注/标签/本人优先级/顺序、归档恢复、选择历史、2—4位比较、筛选/导出、关联准备/材料/申请及个人来源台账。可继续原论文与联系准备，旧Node样本图谱、咨询、反馈、职业探索及导出不变。实现、接口、兼容和验证见[intents/README.md](intents/README.md)。新增私人存储不是全量导师知识库，没有续跑历史批量采集。

## 导师知识库离线维护

[导师知识库工具](../../../../../scripts/mentor_knowledge_base/README.md)提供数据结构说明、增量更新、评论归属复核后的导入和离线图谱生成。实际快照由团队受控数据目录交付。
