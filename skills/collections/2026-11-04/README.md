# 2026-11-04 夜间Skill原始集合

**Goal执行中，尚未完成。** 只收来源中已经存在的SKILL.md；同名、fork、不同路径和版本保留。通用条目的保研操作映射仍是初步标记，未逐条完成适用性评价，也未安装执行。

## 查看资料

- `sources/`：按仓库与固定提交保存的原文及引用资源。目录不自动加入任何Agent的Skill路径。
- `records/`：逐条来源、版本、摘要、获取状态与缺失；实际数据以这些记录及文件为准。
- `index.jsonl`：可用rg或Python检索的索引检查点；新增采集后重新生成。
- `repositories/`：仓库/版本处理记录，包含找到但尚未检查的Skill路径和访问限制。
- `searches/`：市场、网页、Gitee等查询与实际响应范围；搜索命中不计作原文获取成功。
- [COVERAGE.md](COVERAGE.md)：方向和渠道覆盖检查点。
- `external-leads.json`：付费/需登录/源地址待解析等线索，未混入原文数量。
- `summary.json`：本地工作区有时间戳的统计检查点，采集进行时可能落后于逐条文件；远端草稿PR可能尚未推送最新本地原文，已暂存审计范围见STAGED-AUDIT.json，最终交付前需统一核对。

`collected`表示已保存Skill和本轮尝试收集的引用资源；`partial`表示Skill原文已取得而资源存在缺失；`metadata-only`表示仅登记来源（例如许可需核对）；`acquisition-failed`表示本次未取得可保存原文。完整性和适用性分开判断。

来源版本固定，原文未改写。SHA256用于检查本地文件，Git blob摘要用于核对可取得的源树。相同内容的来源关联只作统计，来源条目和文件不合并删除。

## 收集工具与恢复

仓库根目录运行自有的`skills/collection-tools/collect.py`；原始Skill中的脚本仅作为资料保存，不执行。本轮不使用模型API、不改网页或线上服务。

```bash
python3 skills/collection-tools/collect.py summarize
rg 'resume|简历|academic' skills/collections/2026-11-04/index.jsonl
```

GitHub头信息/树及下载缓存位于忽略的`var/research/2026-11-04/collection-cache/`；它们用于恢复和核验，不属于已取得Skill的成功计数。运行中的任务先核对实际进程/工具句柄，再决定是否恢复，不能因日志暂时不变就另起重复采集。

当前仍需完成广泛发现队列、其他渠道、两轮扩展、资源与相关性复核和最终报告。不要把这个阶段的统计当作目标完成。
