# 获取缺口检查点

核对时间：2026-11-04T20:38:51.288605+00:00

这是仍在增长的本地集合快照。没有把未知许可、市场介绍页、失败请求或未完成来源计作原文取得。完整逐项证据在records、repositories、market-source-resolution及查询日志。

## 原文与来源

| 原因 | 条目数 |
| --- | ---: |
| license_requires_review | 19324 |
| source_symlink_alias | 32 |

原文获取失败：106条；仓库不可用尝试：114份记录。错误码只按实际记录解释，curl exit22不能单独证明404，未找到固定提交也不等于整个仓库不存在。

## 引用资源

| 记录的原因 | 发生次数 |
| --- | ---: |
| linked_resource_absent_in_source_tree | 7280 |
| resource_license_requires_review | 1419 |
| source_curl_exit_35 | 139 |
| source_curl_exit_28 | 107 |
| large_resource_not_downloaded | 55 |
| source_curl_exit_56 | 5 |
| source_network_error | 4 |
| source_symlink_not_followed | 2 |
| source_curl_exit_16 | 2 |

发生次数按来源记录保留重复，不能当成独立缺失附件数量。不存在的源链接、网络失败、许可待核对与未下载大文件分别保留原因；不会生成替代原文补齐数量。

4个先前确认的Git LFS图片/动画：原仓库Batch接口返回对象404；已从其他固定MIT来源找到完全相同SHA256与字节长度的文件，作为补充载荷另存，原指针不改。证据见LFS-CROSS-SOURCE-RESOLUTION.json。

## 还需继续

- 完成主源、SkillsMP后续页源、GitHub分区新增源及显式路径补充。
- 完成腾讯通用来源包与发现版本核对、目录名称无法判定用途的说明扫描。
- 处理剩余市场专有入口、必要外部资源、子模块/裸路径指向及有限重试。
- 冻结完整原文与索引后，逐项核对用途证据、来源许可、依赖、资源与查询覆盖，再执行剩余扩展检查。

本轮没有安装或运行第三方Skill，也未调用其中的收费服务。
