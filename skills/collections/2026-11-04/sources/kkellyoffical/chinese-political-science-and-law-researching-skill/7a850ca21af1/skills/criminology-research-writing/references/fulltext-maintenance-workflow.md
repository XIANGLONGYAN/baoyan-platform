# 全文语料维护与验收

本文件用于建立、更新或验收私有全文语料。先读 [全文语料协议](fulltext-corpus-protocol.md) 确认样本与证据标准，再按下列流程运行工具。日常论文起草、润色和审校使用主 Skill 即可。

“下载完成”“全文核验”和“精读完成”是三个不同状态。每刊独立达到 30 篇，且每篇都完成两遍通读并填写带定位依据的精读卡后，才能声称完成期刊级全文特征提炼。不要用多刊合计数掩盖单刊缺额。

从空白模板复制私有工作文件：

```text
assets/candidate-frame-template.json
assets/acquisition-ledger-template.json
assets/criminology-corpus-manifest-template.json
assets/close-read-card-template.json
assets/policy-chain-v2-template.json（仅在正文确有政策主张时复制）
```

`criminology-close-read-card/1.5` 将 `evidenceMode` 视为主模式，用
`evidenceModeTags` 记录辅助模式。证据综合另填 `synthesisProtocol`；纯证据综合不借用经验研究的人群抽样、缺失值或伦理字段。材料族、分析操作、章节功能和写作策略同时保留受控代码与原创概括；代码只用于聚合和对照，不代替逐篇理解。

主精读卡中的 `interpretation.policyChain` 默认填 `null`。只有正文确实提出政策或治理方案时，才复制政策九项论证模板并逐项填写，同时将 `normativeClaimStatus` 设为 `present`；没有规范或制度判断时不得启用政策链。制度发布、执行和效果须分别核对正文证据。九项内容在 `nineItemEvidence` 中逐项标记为正文已报告或正文未报告，并附正文定位。缺项保持缺项，不根据摘要、注释、常识或其他文章补写。

精读卡中的研究问题、概念定义、主要发现和作者解释是对正文的原创转述，须附正文定位。`evidenceAssessment`、`methodCanSupport`、`methodCannotSupport`、`reportingOmissions`、`strongestCompetingExplanations`、`claimEvidenceGaps` 和 `writingActions` 属于编码者的分析或评价。只有作者在正文中实际作出的回应，才写入 `articleResponsesToAlternatives`。1.4 及更旧的精读卡只能用于迁移诊断；重读正文并按 1.5 定编后，才能进入聚合。

按刊期冻结完整候选框后，先运行确定性选样器。如果输入只是题录短名单、只有题名证据，或者缺少审阅者逐条预编码的论证功能、方法与多样性标签，选样器必须拒绝正式输出。预编码须将 `coderType` 记为 `human`、`human_model_assisted` 或 `model_agent`；关键词自动分类不得视为逐条审阅：

```bash
CRIMINOLOGY_SKILL_DIR=/absolute/path/to/criminology-research-writing
python3 "$CRIMINOLOGY_SKILL_DIR/scripts/select_criminology_sample.py" \
  --input /path/to/private-corpus/selection/one-journal-frame.json \
  --output /path/to/private-corpus/selection/one-journal-selection.json
```

只有 `selectionStatus=complete` 且 `formalSelectionAllowed=true` 的报告才能经独立复核后
写入正式语料清单；它仍不表示全文已取得或已通读。
摘要阶段的论证功能和方法类型两项分类预编码，只用于定稿选样。取得全文或完成文件完整性核验后，还须依据正文另行编码；
不得把后来的全文结果回写候选框或选样报告，也不因预编码与全文定编不同而重抽。

候选框和选样报告必须与语料清单文件 `manifest.json` 一起保存在同一私有目录树中。在 `criminology-corpus-manifest/1.5` 版清单中，每刊的 `selectionBindings` 需填入候选框和选样报告相对于清单目录的路径、原始文件 SHA-256、`selectionId` 以及报告中按顺序列出的 `selectedArticleIds`。路径不得使用绝对形式，也不得包含 `..` 或符号链接。准入校验程序会重新运行选样器，核对最终清单中的 30 个 ID、层次、随机种子、排名和题名；手工填写 `selectionStatus` 不能通过这项校验。
这些私有选样文件含逐篇题录，不得公开。

原始全文通过完整性检查后，可先运行自动聚合程序，仅供私有环境内诊断。没有全文精读校验
报告时只会写 `aggregate-provisional.json`：

```bash
CRIMINOLOGY_SKILL_DIR=/absolute/path/to/criminology-research-writing
python3 "$CRIMINOLOGY_SKILL_DIR/scripts/aggregate_criminology_corpus.py" \
  --source-dir /path/to/private-corpus/sources \
  --manifest /path/to/private-corpus/manifest.json \
  --work-dir /path/to/private-derived \
  --expected-count 210 --expected-per-journal 30
```

自动抽取不能替代通读。完成精读卡和复核后，再进行正式全文验收。PDF
校验要求 `pdfinfo` 和 `pdftotext` 位于 `PATH` 中；正文默认由 `pdftotext` 经标准输出进入内存，不落盘，也不写入校验报告。遇到文字层重复或缺失时，先对照原页，按下文的可选提取流程处理。HTML 不得虚构页数：`pageCount`
必须为 `null`，以 `sourceExtent.unit=visible_block` 及开头、中段、结尾结构作为等效验收依据：
当前精读卡使用 `criminology-close-read-card/1.5`。只有两遍阅读完成后，才从
`argumentMap.argumentFunctionPrimary` 与 `method.methodPrimary` 确定基于全文的两项最终分类，
并将语料清单记录的 `classificationEvidenceLevel` 设为 `close_read`。清单中的这两项分类编码
必须与精读卡一致；摘要预编码可与它们不同，但选中 ID、层次、排名和选样绑定保持不变。
`coveragePass.documentCoverage` 必须从文件的第 1 页/可见块连续覆盖到 `sourceExtent`
末页/末块，用于证明整份文献已检查；`analyticPass.articleBodyCoverage` 只从
`articleBody.extent.start` 连续覆盖到 `articleBody.extent.end`，仅编码正文、文内图表和内嵌附录，
不把题名与作者信息、摘要、关键词、页眉页脚、页内注释、尾注或参考文献纳入方法、论证或文风统计。

双栏 PDF 的提取顺序与原页不一致时，按全文协议的“页内行序复核”处理。可选的 `textIntegrity.sourceLineOrderReview` 只允许完整原始行的页内重排，不能修补缺字或拼接文本；核定后的声明和正文哈希须同步到精读卡、清单及派生验收记录。

原刊末页没有独立参考文献标题时，核对印刷终止页及完整收束段，再按全文协议的“末页复核”选用明确页下注尾界或可选 `textIntegrity.articleTailBoundaryReview`。程序未识别尾界只是待复核状态；读者仍可继续阅读原页并提交内容分析，不能停留在文件诊断而声称精读已完成。

若提取结果出现远超原页容量的重复文字，先检查每一页的可见内容。只有替代提取器的文字、公式和图表标记与原页相符时，才能添加 `textIntegrity.pdfTextExtractionReview`，按全文协议使用可选原生文字提取器。它不做 OCR、不修改 PDF，也不自动删除重复句。切换后重新生成整份源行图，重做语义复核、两遍正文阅读及所有定位绑定；旧卡留作历史记录。

更换提取器后仍须检查栏序。末页另一栏的书目可能先于真正的参考文献标题输出；即使切分检查无报错，也可能已经混入正文。逐栏核对正文末句、文内表图、参考标题及后续条目，必要时叠加源绑定的完整行序复核。无报错不能代替这项内容检查。

可选依赖在独立 Python 环境安装，日常安装 Skill 不自动安装它。示例版本与当前集成测试一致；维护者升级依赖后须重新验收受影响的语料。安装方式依据 [PyMuPDF 官方文档](https://pymupdf.readthedocs.io/en/latest/installation.html)。

```bash
python3 -m venv /path/to/private-tools/crim-pdf-venv
/path/to/private-tools/crim-pdf-venv/bin/python -m pip install --index-url https://pypi.org/simple 'PyMuPDF==1.28.2'
/path/to/private-tools/crim-pdf-venv/bin/python "$CRIMINOLOGY_SKILL_DIR/scripts/test_pdf_text_extraction_review.py"
```

之后用同一环境的 Python 执行全文校验、聚合与作者证据检查。程序会核对实际提取器版本；缺少依赖、版本漂移、超量或超时时停止该次提取，不静默退回旧提取器。

每一个源文件都要完成 `textIntegrity.semanticBodyReview`，包括不需人工删行的文件。PDF 默认使用
`poppler-pdftotext-default-utf8/1`；经逐页视觉复核后可显式选择 `pymupdf-native-text-utf8/1`。HTML 使用 `safe-visible-html-blocks/1`。复核坐标使用
`crim-source-lines/1`：先对提取器产生的原始页或可见块做 NFKC 规范化、逐行切分、空白折叠和空行剔除，再进行任何边界清理。每项手工排除都要记录源单元、左闭右开行区间、原因码、首尾行哈希和区间哈希。即使 `manualExclusions=[]`，也要逐项确认八类杂项已审查，并确认文内引注标记、图表数值与显著性标记、实质性表注均已保留。`sourceSha256`、`sourceLineMapSha256` 或 `articleBodySha256` 不一致时，须重新复核。

十六个需做“已见或未见”判定的字段统一使用 1.5 复核容器。`items` 非空时，`absenceCode`、`absenceReason` 为 `null`，`absenceBasisLocators` 为空数组；`items` 为空时，必须同时给出受控的 `absenceCode`、简明且非空的 `absenceReason` 以及非空的 `absenceBasisLocators`。每个条目都用 `origin` 区分 `article_body` 与 `coder_assessment`。纳入规则、排除规则、稳健性或三角互证、文章对替代解释的回应只记正文内容；报告遗漏、主张与证据的缺口、编码者选定的最强竞争性解释只记编码者评估；其余复核字段可依据实际来源选择两者之一。

`reading.analyticPass.locatorReview` 必须绑定当前 `articleBodySha256`，如实记录已定位条目数、定位符数、数字源单元定位复核和语义定位依据复核，并填写复核人与带时区的时间。任何定位数量对不上当前精读卡的情形，都会关闭正式准入。

```bash
CRIMINOLOGY_SKILL_DIR=/absolute/path/to/criminology-research-writing
python3 "$CRIMINOLOGY_SKILL_DIR/scripts/validate_close_read_corpus.py" \
  --manifest /path/to/private-corpus/manifest.json \
  --source-dir /path/to/private-corpus/sources \
  --cards-dir /path/to/private-corpus/cards \
  --scope full-corpus \
  --target-per-journal 30 \
  --output /path/to/private-derived/close-read-gate.json

python3 "$CRIMINOLOGY_SKILL_DIR/scripts/aggregate_criminology_corpus.py" \
  --source-dir /path/to/private-corpus/sources \
  --manifest /path/to/private-corpus/manifest.json \
  --work-dir /path/to/private-derived \
  --expected-count 210 --expected-per-journal 30 \
  --close-read-gate-report /path/to/private-derived/close-read-gate.json \
  --strict
```

只有 `--scope full-corpus` 这一校验范围能生成正式聚合结果，并硬性要求 7 刊各 30 篇、合计 210 篇及
7 条选样绑定全部通过。排查单刊问题时，应明确使用 `--scope journal-diagnostic`；该范围即使检查
通过也保持 `formalAggregationAllowed=false`，其报告会被正式聚合器拒绝。语料清单
中的 `validationScope` 必须与命令行指定的校验范围一致。

每刊至少 6 篇的首轮编码快照和独立复核编码，都必须保留分歧裁定前的原始状态。
`argumentFunctionPrimary`（论证功能）与 `methodPrimary`（方法类型）分别按刊计算；两项分类编码的原始一致率均须不低于 0.80，且科恩 κ 系数（Cohen’s kappa）均须可估、不低于 0.70。分歧裁定后的共同结果，不得回填为原始一致。
二次复核的最终两项分类编码从精读卡定编字段读取：原始编码一致时采用双方一致的编码，有分歧时采用
`adjudicatedCoding`；再将最终结果原样写入语料清单，不得用清单中的记录反过来覆盖精读卡。旧版语料清单和精读卡（包括 1.4）只能生成迁移诊断，不得生成正式聚合结果；分歧裁定前的快照
不得从最终编码自动伪造。

任何数量、授权、文件、阅读卡或复核缺口都会使受影响期刊的 `complete=false`，并使七刊全库校验结果保持 `status=provisional`；此时不能发布稳定期刊画像。

原始全文、题录导出、逐篇抽取文本、作者级笔记和可能还原到单篇文章的特征不得进入公开仓库或 npm 包。公开材料只保留不可反推全文的聚合结论、原创规则、来源边界和复现说明。
