# 来源订阅邀请现场记录

受测业务提交为 `5f8024f46952453934e4e6c61986eee2d6102618`，复审对照基线为 `3b2db394e7ed900be237b791f71faef59b5e934b`。官网 JSON 来自本机隔离账号、临时数据库及真实外部请求。记录只保留公开来源、任务结果及回读字段。以下时间按北京时间列出，JSON 中按各时间戳自己的偏移量解释时间。

| 11 月 24 日 | 操作与可复核字段 |
| --- | --- |
| 11:47 | 配置工作台模型后手动检查，worker 落库三条，目标状态 FOLLOW_SOME_FAILED。 |
| 11:49 | 在新的隔离数据库中，以登录账号查询上海交大机动学院公开原文。核对搜索前及确认前目标为空，再调用确认接口。204 后同账号回读有一个目标「上海交通大学 · 机械与动力工程学院」，日检开启。 |
| 11:49 | 测试驱动读取该时段注册的到期 Huey 周期任务，执行 dispatch，再从实际队列取出 execute 并执行。按账号回读目标的 last_job_id，按任务的 owner 和 notice_ids 读取两条真实公告，原文链接见 [现场结果的 scheduled_worker](official.json)。 |
| 11:50、12:10 | PR 先发布现场摘要，随后同提交复审确认浏览器 CI 通过，并要求提供工具可见的现场证据。[现场摘要](https://github.com/XIANGLONGYAN/baoyan-platform/pull/76#issuecomment-7121478560) · [复审](https://github.com/XIANGLONGYAN/baoyan-platform/pull/76#pullrequestreview-6033521002) |

官网任务状态 succeeded，院系目标同时记录 FOLLOW_SOME_FAILED、last_success 为空，个人公告流为零。已观察到显式确认、持久化和周期任务实际采集。完整首次基线、无人值守运行到下一周期及新增公告送达仍缺现场证据。


## 复核路径

1. 对照受测提交的来源邀请实现和账号接口，用隔离账号请求 `POST /web-api/information-search/topic-source`，传入现场 JSON 的原文 URL 和 official 来源。核对返回原文、归属院系及 notice 邀请。
2. 经 `POST /web-api/information-search/source-invitations/{id}/confirm` 确认，从 `GET /web-api/notices/following` 回读目标、日检状态及任务编号。
3. 使用工作台已有的官网检索配置和真实队列，执行到期的 `baoyan.notices.dispatch` 及其入队的 `baoyan.notices.execute`。按任务编号读取采集条目，分别核对公开来源、目标最后成功时间及 `GET /web-api/notices/following/feed` 的结果。历史任务编号属于当时的临时数据库，复跑将生成新的编号，外部网页内容也可能更新。

拆分前的完整现场记录保存在[历史提交](https://github.com/XIANGLONGYAN/baoyan-platform/tree/cfd268fbe9768626a0e5a627d337cbb95efd3987/docs/reports/source-invitation-field)。

## 官网拆分后复验

[拆分后的真实采集与账号回读](official-split.json) 使用独立业务提交 `60efc0d704243264a2707e25ab5c7f2a13220dae`。首个院系目标确认后开启日检，持同一邀请的第二个账号收到 404，回读零个目标。本次调用注册的到期任务并执行实际入队的 worker，按本人任务记录读出三条公告；院系目标部分失败，个人公告流为零。此前记录使用另一份临时数据库。
