# 2026-11-04 夜间Skill原始集合

**Goal执行中，尚未完成。** 只收来源中已经存在的SKILL.md；同名、fork、不同路径和版本保留。通用条目的保研操作映射仍是初步标记，未逐条完成适用性评价，也未安装执行。

## 查看资料

- `sources/`：按仓库与固定提交保存的原文及引用资源。目录不自动加入任何Agent的Skill路径。
- `records/`：逐条来源、版本、摘要、获取状态与缺失；实际数据以这些记录及文件为准。
- 本地`index.jsonl`：可用rg或Python检索的便捷导出，运行collect.py summarize重新生成；Git中的完整固定索引见INDEX.md。
- [INDEX.md](INDEX.md)、INDEX-MANIFEST.json与indexes/frozen/：同一固定批次的完整CSV/JSONL分片，每片约20MiB；完整逐条元数据通过record_file和Git对象摘要定位。STAGED-SUMMARY与STAGED-AUDIT说明该批次的统计和核对范围。
- 本地`INDEX.csv`与browse中的方向CSV：可用表格软件筛选；CSV字段经过公式转义，源原文未改。当前browse仍是本地阶段导出，固定归档范围以INDEX-MANIFEST为准，最终冻结时会一起刷新。
- `REPORT-CHECKPOINT.json`：本地统计，分开记录有初步任务映射和用途待判定的原文。
- `repositories/`：仓库/版本处理记录，包含找到但尚未检查的Skill路径和访问限制。
- `searches/`：市场、网页、Gitee等查询与实际响应范围；搜索命中不计作原文获取成功。
- [COVERAGE.md](COVERAGE.md)：方向和渠道覆盖检查点；[GAPS.md](GAPS.md)汇总原文、许可、资源和访问缺口，逐条事实仍在原始记录中。
- `external-leads.json`：付费/需登录/源地址待解析等线索，未混入原文数量。
- `BAOYAN-DIRECT.md`：方便人工查看的保研专用来源补查；`DEPENDENCY-HINTS.jsonl`只标记原文提及的API、登录、外部工具或收费服务，未验证运行兼容性。
- `summary.json`：本地工作区有时间戳的统计检查点，采集进行时可能落后于逐条文件；远端草稿PR可能尚未推送最新本地原文，已暂存审计范围见STAGED-AUDIT.json，最终交付前需统一核对。

`collected`表示已保存Skill和本轮尝试收集的引用资源；`partial`表示Skill原文已取得而引用或完整性存在待核对项（含市场元数据哈希差异）；`metadata-only`表示仅登记来源（例如许可需核对）；`acquisition-failed`表示本次未取得可保存原文。完整性和适用性分开判断。

来源版本固定，原文未改写。SHA256用于检查本地文件，Git blob摘要用于核对可取得的源树。相同内容的来源关联只作统计，来源条目和文件不合并删除。

市场包以原始ZIP、发布者版本、包SHA256和可取得的成员哈希固定，source_type明确区分市场包与Git仓库；版本字段不冒充Git提交。公开且许可明确的Skill源码可能仍依赖收费API，源码取得和运行条件分别登记。本轮没有支付、安装或运行这些服务。

## 收集工具与恢复

仓库根目录运行自有的`skills/collection-tools/collect.py`；原始Skill中的脚本仅作为资料保存，不执行。本轮不使用模型API、不改网页或线上服务。

```bash
python3 skills/collection-tools/collect.py summarize
rg 'resume|简历|academic' skills/collections/2026-11-04/index.jsonl
```

GitHub头信息/树及下载缓存位于忽略的`var/research/2026-11-04/collection-cache/`；它们用于恢复和核验，不属于已取得Skill的成功计数。运行中的任务先核对实际进程/工具句柄，再决定是否恢复，不能因日志暂时不变就另起重复采集。

当前仍需完成广泛发现队列、其他渠道、两轮扩展、资源与相关性复核和最终报告。不要把这个阶段的统计当作目标完成。


## 目录与许可补查

大型来源的递归API目录若被截断，使用固定版本Git目录对象补全清单；只克隆无工作区的、过滤文件内容的公共元数据仓库，不检出或运行第三方项目。恢复结果在tree-recovery中。

许可既可能由源LICENSE文件给出，也可能是SKILL.md中的明确标准许可名，见[Agent Skills格式规范](https://agentskills.io/specification)。有源文件则原样保存；仅有明确字段声明时保留原文中的声明和标准链接，标记证据类型，不伪造原仓库LICENSE。未知或冲突继续记录待核对。

用途标记基于Skill自身名称和说明，语料包装目录名（例如english_gpt3.5_8）不当成功能。用途待判定的已取原文保留，不因标签修正删除。所有相关性标记仍是初步归类，不代表执行效果或生产可用性。


## 大小写路径的补充包

少量源仓库同时包含`Command-Reference.md`与`command-reference.md`等路径。本机文件系统不能原样共存这些名字，因此在case-variants中分别保存字节，并提供保留原始相对路径的ZIP补充包。逐条resource_files记录原路径、本地替代位置和ZIP成员名；通过ZIP读取或在大小写敏感文件系统恢复即可得到两个原始变体。源Skill正文没有改写，原有来源条目没有删除。

已确认的4个Git LFS指针，其原仓库对象不存在；另一固定MIT来源提供了与指针SHA256及长度完全一致的附件，已在lfs-payloads中补存并记录跨来源证据。原指针不改，见LFS-CROSS-SOURCE-RESOLUTION.json。

ADAPTATION-PROFILES.json与ADAPTATION-CANDIDATES.jsonl提供基于固定索引的学生操作候选映射和适配提示；它们是审查元数据，不是新写的Skill，不计入原文数量。名称/短描述的字面信号不证明真实功能或运行效果。

## 11月6日收尾补充

按操作方向的完整候选浏览表见[BROWSE.md](BROWSE.md)，保留重复来源与各获取状态。固定索引分片不会省略记录；本地单文件导出只是便捷副本，不另算Skill。

部分市场的下载ZIP与文件列表接口给出不同的_meta.json。只有SKILL.md及其他成员仍匹配发布者清单、下载包版本匹配请求时，才保留该公开许可包，并标partial，明确记录元数据的两种摘要和差异；不声称_meta.json通过发布者哈希核对，也不改写原始ZIP。其他成员不匹配仍拒绝按完整包入库。

引用缺口包括源中出现但未取得的文件提示，其中可能是预期输入、生成输出或示例；尚未逐项判定是否为运行必需。依赖提示同样只记录文本提及。

本轮候选筛选依据既定中英文查询、单元名称、市场描述及实际可读取的说明。大型合集里无任务名称信号且未捕获正文的开发/商业单元，不进行另一次全生态正文抓取；其范围在DESCRIPTOR-CLOSURE和原始manifest中明确保留，不将“未读正文”当作“不存在相关Skill”的证据。已取得的原文一律保留。
