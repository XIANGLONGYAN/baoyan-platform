# 犯罪学全文语料协议：CRIM-30/J

本协议以入选的中国犯罪学核心或特色专业期刊的连续出版区段为单位，每个区段分别建立 30 篇全文精读语料。这些语料用于提炼研究方法、论证结构和可迁移的篇章策略。每个区段都须独立达到 30 篇，不得以多个区段合计 30 篇替代；摘要核验材料和为补充方法覆盖而另行纳入的样本，也不得计入这 30 篇。增补样本的类别比例不得解释为期刊总体比例。

## 目录

1. 协议单位与期刊边界
2. 时间窗与刊期配额
3. 可复现选样
4. 主题与方法平衡
5. 纳入、排除与去重
6. 专刊、更名和版本断点
7. 阅读状态与全文验收
8. 全文精读卡
9. 复核与分歧处理
10. 缺额与替补
11. 聚合、发布与信息披露风险审查
12. 每刊验收清单

配套结构化模板：

- 完整候选框：[../assets/candidate-frame-template.json](../assets/candidate-frame-template.json)
- 全文获取账本：[../assets/acquisition-ledger-template.json](../assets/acquisition-ledger-template.json)
- 语料清单：[../assets/criminology-corpus-manifest-template.json](../assets/criminology-corpus-manifest-template.json)
- 精读卡：[../assets/close-read-card-template.json](../assets/close-read-card-template.json)
- 政策九项论证（仅在正文确有政策主张时复制）：[../assets/policy-chain-v2-template.json](../assets/policy-chain-v2-template.json)

## 1. 协议单位与期刊边界

抽样单位是连续的期刊出版区段 `journalSegmentId`，每个区段目标为 30 篇。先确定期刊名单和出版区段边界并记录日期，再检索文章。

每个期刊区段必须记录：

- 刊名、别名、ISSN/CN、主办单位和 `journalLineageId`；
- CSSCI、北大核心、AMI 等目录的准确类别、版本、证据链接和核验日；
- 仅因犯罪学专业性入选时，在 `journalClass` 中如实标为 `specialist_journal`，不改写成核心期刊；
- 学科范围、刊名和编辑方针是否连续，以及断点判断的官方依据；
- 完整候选框收录篇数、合格篇数、抽中篇数、替补篇数和最终精读篇数。

当前目录身份只用于决定期刊是否进入名单。每篇文章还须记录发表当年的目录身份，不得用当前身份倒推历史身份。

## 2. 时间窗与刊期配额

基线采用截至 `cutoffDate` 所定截止日的最近五个完整出版年度。以截止日 2026-09-02 为例，基线为 2021-01-01 至 2025-12-31；未完整的 2026 年只能进入 `current_year_update`，不得计入基线年度配额。

`primaryWindow.start` 必须是首年 1 月 1 日，`primaryWindow.end` 必须是第五年 12 月 31 日。`primaryWindow.completePublicationYears` 必须严格等于由起止日推导出的五个年份，并且顺序正确、互不重复、彼此连续。每个 `journalSegmentId` 的 `segmentStart` 至 `segmentEnd` 必须覆盖整个基线时间窗；纸刊 `printDate` 必须与 `year` 一致，且落在该窗内。

每刊原则上每年 6 篇：

- 一年恰有 6 个含合格文章的刊期：每期 1 篇；
- 少于 6 期：先从每期抽取 1 篇，再按各期合格文章数，使用最大余数法分配余下名额；余数相同时，依次按固定种子生成的刊期哈希值和 `issueKey` 升序确定顺序。正式样本仍要求单期不超过 2 篇；刊期过少而无法满足时，选样报告保持 `status=provisional`，该刊验收结果保持 `complete=false`；
- 多于 6 期：用固定种子为各期生成哈希值，以“哈希整数值加 1 后除以该期合格文章数”的结果作为优先值，按升序选出 6 个不同刊期，每期 1 篇；比较优先值时使用精确整数交叉乘积，不使用浮点近似。优先值完全相同时，依次按刊期哈希值和 `issueKey` 升序确定唯一顺序。该算法不构成概率比例抽样；
- 网络首发版与纸刊版均按正式纸刊的年、卷、期归属；候选框定稿时仍无纸刊归属者不进入基线；
- 增刊、专刊、合刊和辑刊保留真实期号及 `issueType`，不视为普通期。

若某年确无 6 篇合格研究论文，该刊验收状态保持 `complete=false`。向更早年份扩展时间窗取得的材料，以及落在基线年度之外的跨年材料，只能进入
补充方法覆盖层，不得用无全文、非研究材料或别年文章填充正式年度配额。

本协议区分三类状态：选样约束未满足时，选样报告使用 `status=provisional`；单刊未通过全部验收时，验收结果使用 `complete=false`；只有 7 刊均为 `complete=true` 时，七刊全库校验结果才可脱离 `status=provisional`。下文所称“单刊未完成”均指 `complete=false`，不另造状态值。

## 3. 可复现选样

先完成每刊逐期候选框，在生成或查看排序前写入 `frozenAt`，以此标记候选框已定稿，并锁定候选记录；不得在看过文章结论后改换所谓“更典型”的文章。

种子规则：

    sha256("CRIM-30J-v1|journal_segment_id|window_start|window_end")

单篇排序键：

    sha256(seed + "|" + canonical_article_id)

只有当逐期文章已全部枚举、每条适格决定都有摘要或全文依据、排除项已记录，
且 `completenessAttestation.frozenBeforeRanking=true`，才能把 `candidateFrameStatus` 标为 `complete`。
可以使用离线选样器生成可复现的私有选样报告：

    CRIMINOLOGY_SKILL_DIR=/absolute/path/to/criminology-research-writing
    python3 "$CRIMINOLOGY_SKILL_DIR/scripts/select_criminology_sample.py" \
      --input /private/corpus/selection/one-journal-frame.json \
      --output /private/corpus/selection/one-journal-selection.json

选样器先确定年度刊期配额，再根据逐条显式编码，同时执行论证功能与方法覆盖要求以及作者、机构和特刊上限。硬性约束和覆盖下限的优先级高于哈希顺序。对同样可行的方案，程序依次比较覆盖缺口和集中度，再按 `randomRank` 排序；若 `randomRank` 仍相同，则按 `articleId` 升序确定唯一结果。最终每年保留 4 篇
`representative`（约束基础层）和 2 篇 `diversity`（覆盖关键层）标识。`diversity` 标识只能分配给 `diversityEligible=true` 的逐条预编码记录。每条预编码必须声明
`coderType`（`human`、
`human_model_assisted` 或 `model_agent`）、审阅者、时间和证据层级；关键词脚本不能
代替逐条审阅。选样器不根据题名或摘要自行猜测标签；候选框不完整、
只有题名证据、未满足刊期约束、超过作者上限或机构上限，或多样性配额无解时，只输出
`provisional`。选样报告还要经过独立复核，再映射到正式语料清单；报告生成后，相关条目并不会自动成为全文样本。

正式全文语料清单（`manifest`）使用 `criminology-corpus-manifest/1.5`，必须为每刊填写一条
`selectionBindings`。其中 `candidateFramePath` 和 `selectionReportPath` 是相对于
语料清单所在目录的私有 JSON 路径，不得使用绝对路径、`..` 或符号链接；两个
SHA-256 都按文件原始字节计算。`selectionId` 和有序 `selectedArticleIds` 必须与
`criminology-sample-selection/1.1` 报告完全一致，最终清单中该刊的 30 个
`articleId`、层次、随机种子、排名和题名也必须与报告一致。全文准入校验程序会重新运行
确定性选样器核对结果，仅手工填写 `selectionStatus=selected` 无法通过。候选框和
选样报告含逐篇题录，必须留在私有目录，不得进入公开仓库或公开聚合。

候选框中的 `argumentFunctionPrimary` 和 `methodPrimary` 是摘要阶段的
选样预编码。取得全文、确认文件可以解析、完成文件完整性核验，均只会改变全文获取或核验状态，不会据此生成正文最终编码。只有完成
两遍通读并填好当前精读卡，才能形成正文复核后的最终编码。最终编码可与摘要预编码不同；
不得回写候选框或选样报告，不得改动 `selectedArticleIds`、`selectionLayer`、
`randomRank` 或 `selectionId`，也不因两者不同而重抽或替换。

正式选样完成后，先从 `acquisition-ledger-template.json` 复制每刊独立的私有全文获取账本。全部 30 个正式入选项都应进入全文语料清单，作为逐项跟踪获取、核验和精读状态的记录。账本须逐篇记录已核查的官方来源、机构库或其他合法开放来源，区分
`acquired`、`access_restricted`、`not_found` 和 `rejected_source`，并记录文件哈希、
页数、可抽取性、权利依据和补充材料状态。只有通过完整性与权利核验的
`acquired` 条目才可在语料清单中标为全文已取得或已核验，并填写源文件路径、哈希和完整性字段；尚未取得的正式入选项保留待获取状态。摘要页、搜索片段、登录重定向和来源权限
不明的转载页一律不得算作全文。

每条拟计入全文进度的语料清单记录还必须用 `acquisitionBinding` 绑定私有获取账本的
原始字节 SHA-256、来源类别、`true_fulltext` 结果和实际源文件 SHA-256；待获取条目可以暂缺该字段，但会在校验报告中产生未通过项，不能计入全文数。
准入校验程序会按同一 `articleId` 回溯核验账本；仅在语料清单中写“已获取”不足以通过。
正式验收只接受 `criminology-acquisition-ledger/1.1`、当前协议版本和
`lawful_fulltext_acquisition_ledger` 类型；旧账本必须显式迁移，不能静默沿用。

每年 6 个名额分为：

- representative 4 篇：联合约束选样后的基础层，共 20 篇；它仍受刊期、
  覆盖与集中度限制，不属于无约束随机样本；
- diversity 2 篇：在已入选且有明确预编码的记录中，标识对论证、方法和附加平衡码
  覆盖最关键的 2 篇，共 10 篇。

联合约束会改变最终 30 篇及其两层的类别比例。因此，期刊发文比例、
方法流行度等分布判断只使用完整候选框；不得把 20 篇基础层或全部
30 篇写成概率样本。全部 30 篇仅用于方法、论证功能与行文方式的覆盖。

## 4. 主题与方法平衡

不要只用研究对象划分主题。至少同时编码三条轴线：

- 论证功能（`argumentFunctionPrimary`）：概念/理论；形势/测量；原因/机制；被害/犯罪过程；刑事司法制度运行；预防/干预/评价；
- 犯罪领域（`crimeDomainPrimary`、`crimeDomainTags`）：暴力与性侵；财产与经济；网络与数字；毒品与有组织犯罪；公共秩序；综合或不特定；
- 人群或场景（`populationOrSettingTags`）：未成年人；成年人；被害人；服刑/矫正对象；警务司法人员；家庭/学校/社区；一般总体。

方法主类固定为：

1. 概念、规范、历史与比较研究（`conceptual_normative_historical_comparative`）；
2. 综述与文献计量研究（`review_bibliometric`）；
3. 结构化文献与内容分析（`structured_document_content`）；
4. 统计、调查与定量研究（`statistics_survey_quantitative`）；
5. 访谈、田野、案例与过程研究（`interview_fieldwork_case_process`）；
6. 纵向、空间、网络、实验与评价研究（`longitudinal_spatial_network_experimental_evaluation`）。

每篇文章只能有一个主类，可另记多个标签。摘要阶段的标签处于暂定状态（`provisional`），
精读卡的 `argumentMap.argumentFunctionPrimary` 与 `method.methodPrimary` 才是正文复核后的最终编码；
不得凭题名中的“实证”“机理”“视域”等词归类。

某类别在候选框中至少有 3 篇、跨至少 2 年且来自至少 2 个作者团队时，标为有充分候选支撑的类别（`supported_stratum`）。最终样本应满足：

- 每个受支持的论证功能主类和方法主类原则上至少 2 篇；候选框与语料清单分别使用 `argumentFunctionPrimary` 和 `methodPrimary`，精读卡的正文最终编码字段路径则为 `argumentMap.argumentFunctionPrimary` 和 `method.methodPrimary`；
- 候选框支持至少 4 种方法时，最终覆盖至少 4 种；
- 候选框支持至少 5 种论证功能时，最终覆盖至少 5 种；
- 只有 1 至 2 篇的低频类别（`rare_cell`）可优先纳入，但不能据此推断期刊偏好；
- 同一第一作者或通讯作者原则上不超过 3 篇，同一第一作者机构原则上不超过 6 篇。

候选框确有结构性空白，或与年度、刊期硬性配额冲突时，应在 `balanceExceptions` 中保留说明。选样报告保持 `status=provisional`，该刊验收结果保持 `complete=false`，只能作为补充或方法覆盖语料，不得伪造平衡。

## 5. 纳入、排除与去重

### 纳入

- 原创中文研究论文；
- 核心问题直接涉及犯罪、违法行为、被害、犯罪原因、犯罪控制、警务、刑事司法、监狱矫正、再犯或犯罪预防；
- 理论、规范、实证、历史、比较和综述研究；
- 题名、作者、刊名、年卷期、页码和摘要可由官方或稳定权威来源核验。

候选框的学术纳入与全文获取状态分开：不得因为某篇容易下载就提高其入选机会。
合法全文获取在正式选样报告生成并完成绑定后执行；取得失败是语料完成度缺口，不反向改写候选资格。

### 排除

- 卷首语、编者按、消息、会议报道、书评、征稿、目录、法规转载和人物访谈；
- 没有犯罪现象、行为或刑事司法运行问题的纯法教义论文；
- 不研究犯罪模式、警务决策或司法结果的纯侦查技术、法医学和设备工程论文；
- 译文、转载和未作实质修订的重复发表；可另建比较层，但不进入中文文风基线；
- 摘要、试读页、缺页文件、错误文档和无法确认合法来源的文件，均不得升级为
  `full_text_verified`；这属于获取或质量核验失败，不能成为回溯删除已抽中文章的理由。

### 去重

依次检查：

1. DOI、CNKI、CQVIP、NCPSSD 等唯一标识；
2. 规范化题名、第一作者和年份；
3. 文件 SHA-256；
4. 去页眉页脚后的正文近似相似度；
5. 网络首发、纸刊版、转载版和修订版的人工关系。

网络首发版和纸刊版按同一篇文章处理，但本协议的正式样本采用与最终年、卷、期和页码绑定的纸刊定稿内容。网络首发版只记录在 `versionOf` 所示版本关系中，转载版不进入正式样本。后续修订版与纸刊定稿版存在实质差异时，应记录版本关系和采用理由；正式样本仍采用纸刊定稿版，后续修订版只进入版本比较层。正文相似度达到 90%，且研究问题、材料和结论相同时，正式样本只保留纸刊定稿版。

## 6. 专刊、更名和版本断点

- 同一专刊最多 2 篇，全部专刊原则上不超过 6/30；
- 候选框中专刊文章超过 40% 时，可另建按实际比例抽取的补充层并做剔除专刊后的敏感性分析；正式 30 篇仍不得超过 6 篇专刊，无法满足时选样报告保持 `status=provisional`、该刊验收状态保持 `complete=false`；
- 固定年度述评或常设栏目在 `recurringColumn` 中如实记录，不自动视为专刊；
- 仅刊名变化且主办、编号、宗旨和栏目连续，可保留同一 `journalLineageId`；
- 更名伴随学科范围、宗旨或栏目明显变化时，新建 `journalSegmentId`，不跨区段凑足 30 篇；
- `continuityDecision` 必须有官方公告、版权页或编辑部说明作为依据；无法判定时填 `uncertain`。

## 7. 阅读状态与全文验收

状态必须逐级推进：

    candidate_metadata
    → abstract_checked
    → full_text_acquired
    → full_text_verified
    → close_read

各状态含义：

- candidate_metadata：只有候选题录，不视为已阅读；
- abstract_checked：题名、作者、年卷期、页码和摘要均已核验；
- full_text_acquired：已合法取得本地文件并记录访问依据，尚不等于正文合格；
- full_text_verified：格式、唯一性、题名和正文完整性均通过；
- close_read：完成两遍通读和结构化精读卡。

`full_text_acquired` 或 `full_text_verified` 不得自动改动论证功能和方法类型两项分类编码。只有进入
`close_read` 并完成精读卡的正文最终编码后，才可把 `argumentMap.argumentFunctionPrimary` 和 `method.methodPrimary` 两个正式字段路径中的结果原样写入语料清单对应的 `argumentFunctionPrimary` 和 `methodPrimary`，并且
`classificationEvidenceLevel` 必须严格写为 `close_read`，不得写为 `full_text` 或 `abstract`。

全文核验至少满足：

- PDF/HTML 可正常解析，文件字节数和 SHA-256 已记录；PDF 记实测页数，HTML 记实质可见内容块数，不伪造页数；
- PDF 不少于 4 页；PDF 与 HTML 去除页眉页脚、网页导航及参考文献后的实测正文均不少于 3000 个非空白字符；
- 题名、作者、刊名和年卷期与题录一致；
- 题名须能在 PDF 前两个实质页，或 HTML 的 `title`、`h1`、`h2` 与前 5 个内容块中找到并核对一致；开头、中段、结尾各至少 300 个实测非空白字符；
- HTML 至少有 8 个实质可见内容块；PDF/HTML 的正文末尾须有可辨认的收束部分，可以是“结论”“结语”“余论”或最后一节的收束段。正文之后如有参考文献、注释、作者信息或刊物版式中其他可辨认的文后结构，还须核对文件已经完整覆盖这些文后内容。刊物版式本就不设独立文后结构时，应结合题录终止页、连续页码和末页收束内容，确认文件未被截断；
- OCR 抽检首页、中页和末页；若用于句法统计，字符准确率应达到 98%，否则标为 ocr_semantic_only；
- 补充材料是否需要、是否取得单独记录；缺少被正文明确依赖的关键附件时，不把方法复核标为完成。

为与现有聚合脚本的机器字段保持一致，达到精读条件的记录仍写：

    "status": "full_text_verified",
    "readingStatus": "close_read"

不要把 `status` 直接写为 `close_read`。

## 8. 全文精读卡

每篇必须完成两遍：

1. `coveragePass`（完整性阅读）：按文献顺序读完题名、摘要、正文、文内图表、附录、注释、参考文献及其他文后材料；PDF 登记实际页码覆盖，HTML 登记可见内容块范围。
2. `analyticPass`（分析性阅读）：重建研究问题、概念、数据生成过程、方法、发现、竞争解释、研究限度和篇章功能。

精读卡至少包含：

- 研究问题、对象、法域、时期和分析单位；
- 关键概念及其操作化；
- 材料来源、形成和选入过程；经验研究另记纳排、分母、缺失和伦理依据，证据综合另记文献总体、检索、筛选、评质和综合规则；
- 方法步骤、比较基准、识别假设和方法不能支持的主张；
- 核心发现、零结果、反例、竞争解释和外推边界；
- 论证链及各节功能；
- 受控的主论证功能 `argumentFunctionPrimary` 与次级论证功能
  `argumentFunctionTags`；`argumentFunctionTags` 的每一项必须来自与主码相同的六值词表、
  规范化后唯一且不得等于 `argumentFunctionPrimary`，无次级功能时填 `[]`；
- 可迁移的篇章组织方式、论证方法和语气控制方式；
- 每一项实质判断的 PDF 页码或 HTML 结构定位。

### 8.1 证据模式与证据综合

`criminology-close-read-card/1.5` 将 `evidenceAssessment.evidenceMode` 作为主证据模式，以 `evidenceModeTags` 记录实质参与论证的辅助模式。标签使用与主模式相同的六值词表，须互不重复，也不得重复主模式。`mixed_empirical` 只表示定量与定性材料围绕同一推断实质整合的经验设计。规范制度研究中加入经验分析，或概念理论研究中加入证据综合，均以主模式加辅助标签表示。

主模式或辅助标签含 `evidence_synthesis` 时，`synthesisProtocol.status` 填 `coded`，并逐项记录：

- 目标文献总体、数据库与其他来源；
- 检索策略、截止日、文献分析单位和纳排规则；
- 去重与筛选过程、纳入数及其单位；
- 编码与清洗、质量评价、综合方法；
- 异质性或冲突证据的处理，以及文献覆盖限制。

正文未报告某项时，明确记为 `not_reported_in_article_body`，同时在 `method.reportingOmissions` 说明缺项，不根据摘要、注释或常规做法补写。纯证据综合不强制填写经验研究的 `targetPopulation`、`samplingFrame`、`sampleSizeAndDenominator`、`missingDataTreatment`、`accessAndAuthorization` 或 `ethicsAndConsent`。使用个体层原始数据、未公开敏感材料或重新接触参与者时，增加相应经验模式标签，再启用数据、授权和伦理字段。

### 8.2 推断层级、机制判断与政策论证

`evidenceAssessment` 中各字段分别记录不同问题，不得相互代填：

- `evidenceAssessment.empiricalInferenceLevel` 记录经验推断达到 `description`、`association`、`mechanism` 或 `causality` 中的哪一层；没有经验推断时填 `none`；
- `evidenceAssessment.mechanismEvidence.level` 记录机制证据达到 `theoretical_proposition`、`process_clue`、`mechanism_explanation` 或 `causal_mechanism` 中的哪一层；正文没有机制论证时填 `none`；
- `evidenceAssessment.mechanismEvidence.totalEffectIdentification` 单独记录总效应是 `identified`、`not_identified` 还是 `not_applicable`；理论机制、过程线索和定性解释都不能自动把它提升为 `identified`；
- `evidenceAssessment.mechanismEvidence.pathIdentification` 单独记录机制路径是 `identified`、`partially_identified`、`not_identified` 还是 `not_applicable`，并在 `alternativeMechanismHandling` 中记录替代机制是 `distinguished`、`partially_tested`、`listed`、`not_addressed` 还是 `not_applicable`；
- `evidenceAssessment.normativeClaimStatus` 记录是否存在规范或制度判断，取值为 `present` 或 `none`，不能据此推断制度已经实施或已经产生效果。

组合判断时，理论机制只要求清楚说明原因、中间环节与结果之间的预期关系；过程线索还须有正文材料、时间顺序和定位依据。定性机制解释至少需要两条分别定位的过程记录，定位组合不得重复，并须有正文材料对重要竞争机制作出检验或区分；一处宽范围定位即使重复填写，也只能算一处过程依据。经验机制识别则须达到经验推断中的机制或因果层，并识别具体路径、区分重要替代路径。总效应识别另须有可信比较、明确假设和稳健性核查。两类判断可以同时成立，也可以分别成立。

`interpretation.policyChain` 默认填 `null`。正文确实提出政策或治理方案时，复制[政策九项论证模板](../assets/policy-chain-v2-template.json)，并将 `evidenceAssessment.normativeClaimStatus` 设为 `present`；没有规范或制度判断的文章不得启用政策链。在 `nineItemArgument` 中依次填写 `priorEvidence`（前置证据）、`diagnosis`（问题诊断）、`reason`（分开记录 `empiricalBasis` 与 `normativeBasis`）、`responsibleActor`（责任主体）、`toolAndProcedure`（工具与程序）、`implementationConditions`（实施条件）、`evaluation`（评价办法）、`risks`（权利代价、副作用及风险控制）和 `reviewAndExit`（复审、修正与退出）。制度已经发布、已经执行和确有效果是三个不同判断，必须分别给出正文依据。

`nineItemEvidence` 与上述九项逐一对应；其中 `reason` 仍分为经验根据与规范根据，因而实际复核十个证据槽。正文报告某项时，填 `status=reported`，附上至少一处正文定位，并将三个缺席字段清空。正文没有报告某项时，填 `status=absent`，将 `locators` 设为 `[]`，再填写缺席代码、简明理由和实际复核过的正文定位。使用 `not_reported_in_article_body` 时，`nineItemArgument` 中相应文字须以“正文未报告”起句；使用 `none_identified_after_review` 时以“通读正文后未发现”起句；使用 `not_applicable` 时以“不适用”起句。缺项记录只说明正文边界，不得据常识、摘要、注释或其他文章补成完整政策方案。

### 8.3 受控代码与原创概括

为了稳定聚合同义表达，1.5 卡对四类信息同时记录受控代码和原创概括。受控代码用于跨文本对照，原创概括保留当篇论证的具体内容。

- `materialFamilyCodes`：`official_statistics`、`administrative_records`、`judgments_and_case_files`、`survey_self_report_victimization`、`interview_fieldwork_observation`、`historical_archival_normative_documents`、`digital_trace_spatial_network`、`experimental_intervention_records`、`scholarly_literature_bibliographic`、`other_specified`。
- `analyticOperationCodes`：`concept_definition`、`normative_reasoning`、`historical_tracing`、`functional_comparison`、`classification_content_coding`、`qualitative_coding`、`descriptive_estimation`、`association_modeling`、`causal_identification`、`mechanism_process_tracing`、`prediction_validation`、`spatial_network_analysis`、`evidence_synthesis`、`other_specified`。
- `sectionFunctionCode`：`problem_formulation`、`concept_scope_definition`、`literature_review_gap`、`theory_mechanism_building`、`materials_design`、`analysis_findings`、`alternative_explanations`、`normative_evaluation`、`institution_policy_development`、`limitations_scope`、`conclusion_contribution`、`other_specified`。
- `writingMoveCode`：`state_subclaim`、`define_scope`、`introduce_material`、`present_evidence`、`interpret_evidence`、`compare_alternative`、`calibrate_inference`、`respond_objection`、`bridge_sections`、`derive_implication`、`state_limit`、`other_specified`。

数组中的代码须唯一。选择 `other_specified` 时，在同级 `materialFamilyOther`、`analyticOperationOther`、`sectionFunctionOther` 或 `writingMoveOther` 中填写具体说明；未选择时对应字段保持 `null`。代码不得代替 `sourceTypes`、`designSteps`、`sectionFunction`、`move`、`whyItWorks` 和 `safeReuseInstruction` 中的原创概括。

### 8.4 正文转述与编码者判断

研究问题、概念定义、主要发现和作者解释只记录正文可定位内容的原创转述。`evidenceAssessment`、`methodCanSupport`、`methodCannotSupport` 和 `writingActions` 记录编码者的分析或评价。`articleResponsesToAlternatives` 只记录作者在正文中实际作出的回应。`strongestCompetingExplanations` 记录编码者经比较后选定的最强替代解释，与作者对替代解释的回应分开。

1.5 对十六个可能“正文未报告”或“通读后未发现”的字段使用统一复核容器：`reviewStatus`、`absenceCode`、`absenceReason`、`items` 和 `absenceBasisLocators`。已发现内容时，`items` 中每项必须包含该字段的语义键、`origin` 和 `locators`，同时将三个缺席字段分别设为 `null`、`null` 和 `[]`。`items` 为空时，`absenceCode` 必须从 `not_reported_in_article_body`、`none_identified_after_review` 和 `not_applicable` 中选择，`absenceReason` 必须简明且非空，`absenceBasisLocators` 必须定位实际复核过的正文范围。

`origin` 只接受 `article_body` 和 `coder_assessment`。`inclusionRules`、`exclusionRules`、`robustnessOrTriangulation` 和 `articleResponsesToAlternatives` 只接受 `article_body`；`reportingOmissions`、`strongestCompetingExplanations` 和 `claimEvidenceGaps` 只接受 `coder_assessment`。`measurementErrorRisks`、`selectionBiasRisks`、`sensitivePopulationRisks`、`identificationAssumptions`、`nullOrUnexpectedFindings`、`negativeCasesOrCounterexamples`、`remainingUncertainty`、`scopeConditions` 和 `externalValidityLimits` 按实际来源选择任一值。使用 `coder_assessment` 时，措辞应明确表明这是编码者的审慎判断，不得写成作者在正文中明示陈述。

1.4 及更旧的精读卡不具备这些完整来源边界和缺席决定，只能用于迁移诊断。校验器不从旧卡的自由文本或空数组推测来源与缺席原因。迁移时须逐篇重读正文，并按 1.5 重新定编。

笔记以原创转述为主，不保存可识别句法指纹，不积累长引文。自动摘要、词频和关键词命中只能辅助，不能替代全文通读。

定位符必须使用可由程序复验的结构，不写 `"pp.2-4"` 这类自由文本。PDF
单页用 `{"page": 2}`，连续页用 `{"page": 2, "pageEnd": 4}`，
图表或节标题可再加 `"anchor"`。HTML 使用正整数 `block`/`blockEnd`，
不得用自由文本 `section`/`paragraph` 代替以数字标示的内容块范围，也不得伪造 PDF 页码。

`criminology-close-read-card/1.5` 用 `sourceExtent` 区分 `page` 和
`visible_block`，并按 `crim-article-body/5` 分别记录
`documentCompleteness` 和 `articleBody`。题名、作者信息、摘要、关键词、网页导航和页面框架文字、
注释与参考文献可用于整份文档完整性验证，但不进入正文字数、句法和信号统计。
结论或正文收束部分属于正文，须与其后的注释和参考文献分开。不能确定前后边界时必须
`manual_review`，不得让长摘要、试读或登录页通过字数阈值。同时记录实测正文开头/中段/
结尾状态，并在 `argumentMap` 内保存正文复核后的论证功能最终编码。PDF 的 `pageCount`
为实测整数；HTML 的 `pageCount` 必须为
`null`。准入校验程序读取 `pdftotext` 的标准输出，或使用安全的 HTML 解析器，并在内存中临时重算相关指标；程序不写入正文文件，也不在校验报告中保留题名或文本片段。
开头、中段、结尾的最低字符量也只在精确切分出的正文行上计算。摘要或参考文献与正文共页时，文前、文后字符不得计入正文完整性所需的字符数。
自动切分只有在前部摘要/关键词边界之后才接受编号正文起点；缺少可观察的关键词
边界，或编号只出现在摘要内部时，保持 `manual_review`，不得猜测正文开始位置。
若关键词之后、首个编号标题之前已有导入段或其他实质正文，应单独填写
`textIntegrity.articleBodyBoundaryReview`：
程序在该区间检出不少于 100 个可见字符、汉字占比不低于 40%、且至少有 2 个完整句子时，
返回 `possible_unnumbered_body_before_first_heading`，并停止正文统计，等待人工确定起点。

```json
{
  "status": "complete",
  "start": {"sourceUnit": 2, "firstIncludedLineIndex": 4},
  "reviewedBy": "REVIEWER_ID",
  "reviewedAt": "2026-09-03T18:30:00+08:00"
}
```

`sourceUnit` 从 1 起算，`firstIncludedLineIndex` 从 0 起算，坐标与页下注及语义纯度复核共用 `crim-source-lines/1`。PDF 源单元是 `pdftotext -enc UTF-8 SOURCE -` 不带 `-layout` 生成的原始物理页；HTML 源单元是安全解析器选出的原始可见内容块。每个源单元先做 NFKC 规范化，再分行；分行后将连续空白折叠为单个 ASCII 空格，删除行首行尾空白和空行。重复页眉页脚、页码、页下注和其他边界材料均在坐标固定后处理，不得先删行再编号。人工起点必须
位于已确认的摘要与关键词边界之后，并先于页下注排除执行。`complete` 必须同时提供起点、
审阅者标识和带时区的时间；无需人工起点时，写 `not_required`，`start`、`reviewedBy` 和
`reviewedAt` 均为 `null`。页码、内容块或行号越界，人工起点位于关键词之前，
或人工起点晚于程序已识别的首个正文标题时，正文校验不通过。
`textIntegrity.articleBodyStartProcessing` 由程序重算，保存最终起始源单元、行号和人工起点使用状态，
不保存正文文字。

所有页下注都必须从正文中排除。`crim-article-body/5` 可根据页底分隔线、重复注码和
来源提示识别边界；识别证据不足时，该文档保持 `manual_review`，由审阅者逐页确定首行
应排除内容。人工输入写在 `textIntegrity.pageNoteBoundaryReview`：

```json
{
  "status": "complete",
  "boundaries": [
    {"sourceUnit": 6, "firstExcludedLineIndex": 28}
  ],
  "keepSourceUnits": [7],
  "reviewedBy": "REVIEWER_ID",
  "reviewedAt": "2026-09-03T18:30:00+08:00"
}
```

`sourceUnit` 从 1 起算，对应 PDF 的实测页码；`firstExcludedLineIndex` 从 0 起算，
对应 `crim-source-lines/1` 中该页的第一行页下注。同一 `sourceUnit` 只能出现一次。
`keepSourceUnits` 记录经人工确认应全部保留的页，适用于回归表显著性星号、正文括号编号等自动识别假阳性。
程序对这些页跳过页下注自动切分。一页不得同时出现在 `boundaries` 和 `keepSourceUnits`，
两组中的页码均须唯一且按升序排列。
有人工保留或切分决定时，`status` 必须为 `complete`，并填写审阅者标识和带时区的时间；
无须人工决定时，写 `not_required`，边界数组和保留页数组均为空，审阅者和时间均为 `null`。
空决定不得标为 `complete`，越出文档范围或页内行范围的边界不通过校验。HTML 以可见内容块为单位，
不接受 PDF 页底行边界；应填 `not_required`，并由正文与文后注释的结构边界排除注释。
若 HTML 把物理页的页下注混入正文块且无法结构化分离，该来源不能通过正文验收。

`textIntegrity.pageNoteProcessing` 由程序重算，只保存处理状态、布尔值和受影响的源单元编号。
`no_exclusion_boundary_detected` 表示本次算法未形成排除边界，不能扩大解释为文档绝对不含页下注。

### 8.5 正文语义纯度复核

自动切分通过后，每个源文件还要完成一次显式的 `textIntegrity.semanticBodyReview`。这项要求覆盖全部正式样本，包括审查后确认无须手工删除的文件。不得由“未检出杂项”推定人工复核已完成。

提取器版本固定如下：

- PDF：`poppler-pdftotext-default-utf8/1`，命令为 `/usr/bin/pdftotext -enc UTF-8 SOURCE -`，不使用 `-layout`；以换页符分页，只可删除超出 `pdfinfo` 页数的末尾空片段，处理后页数必须与 `pdfinfo` 完全一致，不得补齐或截断。
- HTML：`safe-visible-html-blocks/1`，按 `article`、`main`、`body` 的优先顺序选取实质可见块，不执行脚本或发起网络请求。

`crim-source-lines/1` 的行坐标从上述原始页或原始可见块生成，须保留空源单元。`sourceLineMapSha256` 的输入是全部源单元行数组的规范 JSON（UTF-8、不转义中文、无多余空白），前缀为 `crim-source-lines/1\n`。任何自动删除都在该哈希和坐标固定之后执行。

完整复核必须按固定顺序记录八类审查对象：`byline_affiliation`、`funding_project`、`publication_metadata`、`running_header`、`decorated_page_number`、`page_note_definition`、`editor_information`、`english_tail_metadata`。同时将 `bodyCitationAnchorsPreserved`、`tableValuesAndSignificancePreserved` 和 `substantiveTableNotesPreserved` 全部确认为 `true`。回归表的显著性星号、引用号码及能够改变数值解释的表注均属于正文证据，不得当作页码或页下注删除。

```json
{
  "status": "complete",
  "sourceSha256": "<源文件的 SHA-256>",
  "coordinateSystemVersion": "crim-source-lines/1",
  "extractorProfile": "poppler-pdftotext-default-utf8/1",
  "sourceLineMapSha256": "<原始行坐标图的 SHA-256>",
  "reviewedCategories": [
    "byline_affiliation", "funding_project", "publication_metadata",
    "running_header", "decorated_page_number", "page_note_definition",
    "editor_information", "english_tail_metadata"
  ],
  "preservationChecks": {
    "bodyCitationAnchorsPreserved": true,
    "tableValuesAndSignificancePreserved": true,
    "substantiveTableNotesPreserved": true
  },
  "manualExclusions": [],
  "reviewedBy": "<复核者标识>",
  "reviewedAt": "2026-09-03T18:30:00+08:00"
}
```

需要手工排除时，`manualExclusions` 中每项只包含 `sourceUnit`、`startLineIndex`、`endLineIndexExclusive`、`reasonCode`、`firstBoundaryTokenSha256`、`lastBoundaryTokenSha256` 和 `rangeSha256`。行区间左闭右开；原因码只能使用上述八类审查对象。首尾哈希分别对规范化后的完整边界行求 SHA-256；区间哈希对区间内规范化行以 LF 连接且末尾不加 LF 后求 SHA-256。各区间须排序、唯一、不重叠，且只能排除结构切分后仍在正文中的杂项；不得覆盖自动页眉页码、页下注、正文起点、结论起点或文后边界。

程序从最终保留的规范化正文行计算 `articleBodySha256`：各行以 LF 连接，末尾不加 LF。`semanticPurityStatus` 只有在源文件哈希、提取器版本、行坐标图哈希、完整审查类别、保全检查、人工排除区间及复核来源全部通过时才可为 `pass`。`semanticExclusionSummary` 记录区间数、排除行数和排除可见字符数，不保存正文或被排除文字。

#### 可选 PDF 原生文字提取复核

默认提取器的文字层存在重复、不可见文字或缺行时，先对照所有原页判断。页内整行重排不能解决这些问题。可选择已适配的 `pymupdf-native-text-utf8/1`，并在 `textIntegrity.pdfTextExtractionReview` 中保存以下严格声明：

```json
{
  "schemaVersion": "crim-pdf-text-extraction-review/1",
  "status": "complete",
  "profile": "pymupdf-native-text-utf8/1",
  "engineVersion": "<实际提取器版本，如1.28.2>",
  "sourceSha256": "<原PDF哈希>",
  "reviewedBy": "<实际复核者标识>",
  "reviewedAt": "<实际完成时刻，含时区>",
  "reason": "<原提取问题及替代提取核对结果>",
  "allPagesVisuallyCompared": true,
  "reviewSha256": "<声明哈希>"
}
```

声明哈希按 `crim-pdf-text-extraction-review/1\n` 加上移除自身哈希字段后的规范 JSON 计算，规范化规则与下文行序复核相同。实际提取在当前 Python 的隔离子进程中执行，并核对版本、物理页数、时限和输出上限。此路径只提取原生文字，不进行 OCR 或改写原文。

切换提取器后，`crim-source-lines/1` 的编号规则不变，但行内容及源行图必须重新生成。`semanticBodyReview` 与可选行序复核须共同绑定新的提取器标识和完整源行图；旧 Poppler 行号、正文哈希和定位不得直接沿用。替代结果仍有漏字、公式失真或不可确定的隐藏内容时，继续人工处理，不进入正式聚合。

#### 原刊未设独立文后结构时的末页复核

原刊没有参考文献标题或编辑信息时，不能为通过程序而补造文后结构。先核对连续印刷页码、题录终止页和末段收束内容，确认原文件完整；再区分正文末句、页底注释及页码。

末页有清晰来源注释时，优先沿用已完成的 `pageNoteBoundaryReview`。程序仅在没有自动尾界且审核切点位于最后物理页的较后位置时，将可识别的来源注释起点用作尾界，并输出 `tailBoundaryFallback`。普通编号、显著性表注不作为此类尾界。

末页确无独立文后结构时，可添加 `textIntegrity.articleTailBoundaryReview`：

```json
{
  "schemaVersion": "crim-article-tail-boundary-review/1",
  "status": "complete",
  "sourceUnit": 8,
  "firstExcludedLineIndex": 41,
  "sourceSha256": "<原PDF哈希>",
  "sourceLineMapSha256": "<整份原始行图哈希>",
  "coordinateSystemVersion": "crim-source-lines/1",
  "extractorProfile": "poppler-pdftotext-default-utf8/1",
  "reviewedBy": "<实际复核者>",
  "reviewedAt": "<实际完成时刻，含时区>",
  "visualTerminationChecked": true,
  "reason": "<终止页、正文末句与排除范围的核对结论>",
  "reviewSha256": "<声明哈希>"
}
```

示例坐标仅说明字段含义，不能照填。该版本只支持 Poppler PDF 原始行；`sourceUnit` 必须为最后物理页，`firstExcludedLineIndex` 是首个不纳入正文的原始行，等于该页行数时表示取至文件末尾。声明不能删除中间正文，也不能与自动识别的文后尾界同时使用。程序检查页码、范围、较早切点及哈希；是否遗漏收束段、是否混入注释，仍须依据原页实质复核。

声明哈希采用前缀 `crim-article-tail-boundary-review/1\n`，其余规范 JSON 规则同页内行序复核。更新尾界后重新生成正文、语义复核和定位绑定；没有实际读完新确定的正文范围时，不沿用旧精读完成状态。

#### 双栏 PDF 的页内行序复核

部分双栏 PDF 会把左右栏的行交错输出，导致参考文献标题出现在尚未读完的正文之前。遇到这种情况，先对照原页检查视觉顺序；不得直接把标题后的所有文字删掉。原始行已经混合两栏内容、需要拆词拼句时，本规则不适用，该篇继续等待人工处理。

能够仅靠整行重排恢复顺序时，可在 `textIntegrity` 中添加 `sourceLineOrderReview`，模式为 `crim-source-line-order-review/1`。该字段仅适用于 PDF，默认不填写；旧卡及未复核页面继续使用原提取顺序。正式声明必须且只能包含下列字段：

```json
{
  "schemaVersion": "crim-source-line-order-review/1",
  "status": "complete",
  "sourceSha256": "<原 PDF 的 SHA-256>",
  "coordinateSystemVersion": "crim-source-lines/1",
  "extractorProfile": "poppler-pdftotext-default-utf8/1",
  "sourceLineMapSha256": "<原始行图的 SHA-256>",
  "reviewedBy": "<实际复核者>",
  "reviewedAt": "<实际复核时间，含时区>",
  "unitOrders": {"3": [0, 2, 1, 3]},
  "keepSourceUnits": [3],
  "reviewSha256": "<整份复核声明的 SHA-256>"
}
```

上例仅演示一页恰有四条原始行时的字段结构。真实复核必须把所列每页的全部原始行索引各写一次，禁止重复、遗漏、越界、跨页移动或拆分文字。页号从 1 起算、行号从 0 起算；`keepSourceUnits` 必须等于按升序排列的全部重排页号。重排页跳过页下注的自动阈值切分，也不能同时填写人工页下注切点；该页残留的非正文内容需用原始坐标下的语义排除区间逐项处理。这一设置不免除页下注检查。

`reviewSha256` 对移除自身字段后的完整声明计算：按键排序的规范 JSON，UTF-8、中文不转义、无多余空白，前缀为 `crim-source-line-order-review/1\n`。源 PDF、原始行图、原始行号均保持不变；程序仅在边界判断前应用核定顺序。全文校验、聚合和作者证据复核使用同一声明回放。修改行序后必须重算正文哈希、字符数和定位绑定，并重新核对正文头尾及两遍阅读记录，不能沿用原来被误截正文的通过状态。

正文字数、句法与信号统计只能在 `crim-article-body/5` 的切分、人工输入和派生绑定全部通过后使用。
1.4 及更旧的精读卡和语料清单只能生成迁移诊断；旧版正文统计与完整性绑定必须在逐篇复核后重算至 `/5`，不得直接通过现行校验。

自动切分通过只说明边界处理能够复现。完整性阅读还须逐页核对切分后的正文，确认其中没有署名、作者单位、项目说明、装饰页码、页眉页脚、页内注释或英文文后信息。发现真实残留时，全文核验状态不得保持通过；应将文档退回 `manual_review`，修正切分规则或人工边界，再重新计算正文字符数、边界绑定、精读定位和派生统计。审阅者不得为了维持旧字符数而保留已经确认的非正文内容。

两遍阅读各自填写带时区的 `startedAt`/`completedAt`；必须先完成完整性阅读，再开始分析性阅读。
`acquiredAt` 记录有依据的全文取得时间，阅读及两遍通读的开始时间均不得早于它。开始和结束时实际读取时钟，不猜写时间，也不从其他精读卡沿用。复核发现时间无依据时，保留旧稿并重新通读后记录真实时间；不能只移动时间戳。复制到正式目录不会改变原取得时点，新的文件修改时间不能据此覆盖已记录的获取事件。

完整性阅读的 `documentCoverage` 必须在
`sourceExtent` 内从 1 无缝覆盖到末端，用于证明当前文件内的全部源单元均已检查。该覆盖记录本身不能证明来源文件没有缺页或截断；还须结合题录页码、文内页码连续性、正文收束和文后结构完成文末完整性核验。分析性阅读的 `articleBodyCoverage` 则必须严格从
`articleBody.extent.start` 无缝覆盖到 `articleBody.extent.end`；题名、摘要、
关键词、作者信息、作者简介、页眉页脚、页内注释、尾注、参考文献和切分边界之后的文后材料不得进入分析统计。正文边界内的图表和内嵌附录仍按正文处理。
精读卡还必须将 `reading.analyticPass.analysisScope` 写为
`article_body_only`，并在 `excludedMaterialCategories` 中逐项记录已排除的文前、文后材料。
`notes_and_references` 包括页内注释、尾注和参考文献；它们在完整性阅读中核对，不得用于方法、论证或文风编码。
若正文边界与文前或文后材料共页，页码仅表示所在源单元，编码者仍只分析
该页内经切分器确认的正文行。`tablesAndFigures`、`notes`、`appendices`
只能是 `read`、`not_applicable` 或 `unreadable`；正式完成只接受前两者。

分析性阅读完成后，还要填写 `reading.analyticPass.locatorReview`。其 `articleBodySha256` 必须与当前语义复核后的正文哈希完全一致；`locatedEntryCount` 和 `locatorCount` 必须分别等于精读卡中有实质定位的条目数和定位符总数；`numericSourceUnitLocatorsChecked` 与 `semanticAnchorsChecked` 必须为 `true`；`reviewedBy` 和 `reviewedAt` 分别记录复核人及带时区的复核时间。正文哈希变动、定位数量不符或任一复核项未完成时，该卡须重新定位复核。

## 9. 复核与分歧处理

每刊至少抽取 6 篇（20%），由另一名未参与首轮编码的编码者独立复核。复核者先阅读原文并填写空白模板，不预先查看首轮结论。

至少复核：

- 纳排与犯罪学相关性；
- 精读卡正文最终字段 `argumentMap.argumentFunctionPrimary`、`method.methodPrimary`，复核快照中对应的 `argumentFunctionPrimary`、`methodPrimary`，以及关键主题标签；
- 研究问题、材料、主要发现及证据页码；
- 推断层级、局限、伦理风险和可迁移的篇章策略；
- 全文完整性及是否出现过长摘录。

精读卡必须分别保留分歧裁定前的 `primaryCodingSnapshot` 和 `independentCoding`；两份快照均须原样保留，不得相互覆写。所有分歧都要按字段记录原编码、复核编码、理由和 `adjudicatedCoding`，不得只保留最终值。一致率及科恩 κ 系数（Cohen’s kappa）只根据两份原始编码计算；分歧裁定后得到相同结果，也不得回填为原始一致。

每刊对 `argumentFunctionPrimary`（论证功能）和 `methodPrimary`（方法类型）分别计算，不合并标签空间；两项分类编码的原始一致率均不得低于 0.80，κ 系数均须可估且不得低于 0.70。若边际分布使期望一致率为 1，κ 系数不可估，不得写成 1；应扩大或分层抽取复核样本。未达到阈值时，先澄清编码手册，再追加复核；仍未达到则该刊不得发布稳定画像。

最终两项分类编码以当前精读卡的
`argumentMap.argumentFunctionPrimary` 和 `method.methodPrimary` 为准。未入选二次复核时，这两个字段采用首轮正文最终编码；
入选后，两份原始编码一致时采用一致编码，存在分歧时采用完整的 `adjudicatedCoding`。
语料清单的两项分类编码必须与精读卡最终码完全一致，不得用清单中的摘要旧码覆写精读卡；分歧裁定后也不得覆写 `primaryCodingSnapshot` 或 `independentCoding`。

## 10. 缺额与替补

正式 `selectedArticleIds` 依据定稿候选框和确定性选样报告生成；在 `selectionBindings` 完成绑定后，不得因获取是否便利而替换。
获取失败、权限受限和质量核验失败均进入 `attritionLog`；该刊验收状态保持 `complete=false`，
直到原先抽中的文章达到全文核验与精读验收条件。正式语料清单的 `replacementFor` 必须为
`null`，且 `maxAccessReplacementCount=0`。

为评估访问偏差，可另建不与正式语料合并的可得性补充层，但必须标为
`access_biased`/`supplementary`，不能计入正式 30 篇，也不得用于计算期刊写作特征的频率分布。
若研究设计必须更换样本，应另立协议版本，重建并重新定稿候选框，同时保留前版选样与变更理由；
不得将更换后的样本称为当前 `CRIM-30/J v1` 的原始确定性样本。相邻年份材料、向更早年份扩展时间窗取得的材料或摘要材料，均不能填补正式样本缺额。

## 11. 聚合、发布与信息披露风险审查

取得全文后，可以先运行聚合诊断；没有与当前语料清单对应的精读校验报告时，
只能产生 `aggregate-provisional.json`。完成全部精读卡后先运行：

    CRIMINOLOGY_SKILL_DIR=/absolute/path/to/criminology-research-writing
    python3 "$CRIMINOLOGY_SKILL_DIR/scripts/validate_close_read_corpus.py" \
      --manifest /private/corpus/manifest.json \
      --source-dir /private/corpus/sources \
      --cards-dir /private/corpus/cards \
      --scope full-corpus \
      --target-per-journal 30 \
      --output /private/derived/close-read-gate.json

然后使用已经通过且载明语料清单 SHA-256 的报告生成正式聚合：

    python3 "$CRIMINOLOGY_SKILL_DIR/scripts/aggregate_criminology_corpus.py" \
      --source-dir /private/corpus/sources \
      --manifest /private/corpus/manifest.json \
      --work-dir /private/derived \
      --expected-count 210 \
      --expected-per-journal 30 \
      --close-read-gate-report /private/derived/close-read-gate.json \
      --strict

聚合器必须复用准入校验程序所用的 PDF 页边界清理规则、页下注人工边界和安全 HTML 正文节点选择顺序（`article`、`main`、`body`）。计算词汇或句法特征前，必须逐项复验语料清单中的
`bodyCharCount`、`sourceExtent`、`documentCompleteness`、`articleBody` 和
`textIntegrity`。聚合器还要用当前源文件哈希重放 `semanticBodyReview`，并复验 `semanticPurityStatus=pass` 与 `articleBodySha256`。任一项缺失或不一致即判定校验不通过；不得另用包含导航、页眉页脚、
摘要或参考文献的宽松提取结果生成正式统计。

只有 `--scope full-corpus` 才能使 `formalAggregationAllowed=true`，该范围固定要求
7 刊、每刊 30 篇、合计 210 篇，并要求 7 条选样绑定全部复验通过。排查单刊问题时，应明确使用 `--scope journal-diagnostic`；它要求语料清单中恰有 1 刊，即使全部检查通过
也不能生成正式聚合结果，不能把其报告传给聚合器充当全库准入校验报告。清单的
`validationScope` 必须与命令行指定的校验范围完全一致，否则判定校验不通过。
校验报告在 `journalResults` 中逐刊输出 `selectionBindingVerified` 和 `semanticPurityVerifiedCount`；每刊后者必须等于 30，全库 `sourceIntegritySummary.semanticPurityVerifiedCount` 必须等于 210。只有选样绑定核验通过且其余全文验收条件全部满足时，该刊的 `complete` 才能为 `true`。

原始全文、OCR 文本、逐篇题录、逐篇精读卡、按作者汇总的笔记和可能据此识别具体文章的特征，只存放在私有目录，不进入 Git、公开仓库或 npm 包。全文校验程序对 PDF/HTML 的解析文本仅保留在进程内存中，报告只保留计数、布尔状态、算法版本和错误码。去掉题名、路径和标识符之后，聚合数据仍可能暴露单篇记录；发布前须检查总体与分组结果之间的表间差分、稀疏组合和小样本单元。若结合公开表格或计算差分后能够识别具体记录，应不发布相应分组，或合并统计层级，并重新完成 `corpusQa.privacyAudit`。对外发布的内容限于：

- 协议、空白模板和合法来源说明；
- 经上述审查，无法通过合理可预见的方法识别具体记录的聚合统计；
- 多刊共同出现的原创方法与写作规则；
- 时间窗、缺额、偏差、阅读状态和不确定性。

针对特定作者的分析，只记录跨多篇文本稳定出现、可以归因于该作者且不涉及语言指纹的研究策略。不得形成模仿特定作者的规则，也不得发布原句、标题套式、惯用隐喻、罕见转折序列或句法指纹。

## 12. 每刊验收清单

只有全部满足，校验报告中该刊的 `complete` 才能为 `true`：

- 恰好 30 篇唯一文章的 `status` 为 `full_text_verified`，且 `readingStatus` 为 `close_read`；
- 该刊候选框和确定性选样报告的 `candidateFramePath`、`candidateFrameSha256`、
  `selectionReportPath`、`selectionReportSha256`、`selectionId` 和有序
  `selectedArticleIds` 与最终语料清单逐项绑定；
- 五个连续完整年度各 6 篇；任何年度偏离都会使选样报告保持 `status=provisional`、该刊验收结果保持 `complete=false`，不能用 `balanceExceptions` 中的例外记录满足正式验收条件；
- 30 个文件均有合法来源、字节数、SHA-256 和实测完整性核验；PDF 有页数，HTML 有可见内容块范围且 `pageCount=null`；
- 30 个文件都完成绑定源哈希、行坐标图和提取器版本的正文语义纯度复核，三项证据保全检查全部通过；
- 唯一标识、题名、作者、文件哈希和近似正文去重通过；
- 专刊、作者和机构硬上限全部通过；有例外时只进入补充层；
- 20 篇 `representative` 和 10 篇 `diversity` 标识完整；
- 候选框支持的主题和方法达到覆盖标准；
- 每篇都有完整精读卡和 PDF 页码/HTML 结构覆盖，`locatorReview` 与当前正文哈希及定位数量完全相符；
- 至少 6 篇完成独立复核，分歧已裁定并达到一致性阈值；
- 全文获取替换数为 0；任一原先抽中的文章未达全文验收条件时，该刊保持 `complete=false`；
- 公开产物通过全文、长摘录、个人语言指纹、路径和凭据泄漏检查；
- 该刊以 `journal-diagnostic` 范围通过内容验收；单刊不得运行带 `--strict` 选项的正式聚合。

上述清单是单刊内容验收。只有 7 刊全部通过，并以 `full-corpus` 范围对全部
210 篇进行全库验收，才以 `--strict` 开放全库正式聚合；单刊 `journal-diagnostic`
通过不等于全库完成，其报告也不能传给聚合器充当正式验收报告。
