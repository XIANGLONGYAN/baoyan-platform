# 知乎公开内容搜索

服务端在私有环境设置 `ZHIHU_ACCESS_SECRET` 后可调用 `ZhihuSearch.from_environment()`，未配置时返回 `None`。每个工作进程复用一个实例。

`await source.search(query, count=3)` 请求知乎站内搜索，单次最多 10 条。返回内容 ID、类型、标题、作者、知乎原文链接、创建和编辑时间，以及索引摘要。原文链接保留知乎提供的归因参数，返回对象始终标记 `evidence_level="search_excerpt"` 和 `detail_read=False`。界面可用原文链接让用户复核，证据筛选不能将摘要当作已读原文或已核验公告。

每次调用先查询当日知乎站内搜索剩余免费额度，同一实例串行执行额度查询和搜索。余额不足、状态未知、鉴权失败或接口异常时返回 `ZhihuSearchError`。工作台网页和定时 worker 共用数据目录内的 `zhihu-quota.sqlite3` 锁，将额度查询与搜索放在同一互斥区间。官方额度查询与扣费是不同请求，其他应用如使用同一凭据仍可能同时消耗额度，试点使用独立的官方凭据。适配器仅连接官方 REST 端点，搜索结果指向的链接不由适配器访问。

验证命令 `uv run --project backend --frozen pytest -q backend/tests/test_zhihu_connector.py`。

[站内搜索](https://developer.zhihu.com/docs?key=zhihu_search) · [额度查询](https://developer.zhihu.com/docs?key=quota) · [服务价格](https://developer.zhihu.com/docs?key=billing_price)

关注到收件箱的配置、去重和取消见[定时关注](../information_search/FOLLOWS.md)。已有授权账户和真实结果尚需在部署环境验收。
