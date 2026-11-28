# 知乎公开内容搜索

服务端在私有环境设置 `ZHIHU_ACCESS_SECRET` 后可调用 `ZhihuSearch.from_environment()`，未配置时返回 `None`。每个工作进程复用一个实例。

`await source.search(query, count=3)` 请求知乎站内搜索，单次最多 10 条。返回内容 ID、类型、标题、作者、知乎原文链接、创建和编辑时间，以及索引摘要。原文链接保留知乎提供的归因参数，返回对象始终标记 `evidence_level="search_excerpt"` 和 `detail_read=False`。界面可用原文链接让用户复核，证据筛选不能将摘要当作已读原文或已核验公告。

每次调用先查询当日知乎站内搜索剩余免费额度，同一实例串行执行额度查询和搜索。余额不足、状态未知、鉴权失败或接口异常时返回 `ZhihuSearchError`。工作台网页和定时 worker 共用数据目录内的 `zhihu-quota.sqlite3` 锁，将额度查询与搜索放在同一互斥区间。官方额度查询与扣费是不同请求，其他应用如使用同一凭据仍可能同时消耗额度，试点使用独立的官方凭据。适配器仅连接官方 REST 端点，搜索结果指向的链接不由适配器访问。

验证命令 `uv run --project backend --frozen pytest -q backend/tests/test_zhihu_connector.py`。

[站内搜索](https://developer.zhihu.com/docs?key=zhihu_search) · [额度查询](https://developer.zhihu.com/docs?key=quota) · [服务价格](https://developer.zhihu.com/docs?key=billing_price)

关注到收件箱的配置、去重和取消见[定时关注](../information_search/FOLLOWS.md)。已有授权账户和真实结果尚需在部署环境验收。

## 生产环境配置知乎搜索

代码合入并发布后，由管理员将包含单个字段 `ZHIHU_ACCESS_SECRET` 的 JSON 上传到服务器私有目录，例如 `/etc/yanluai/zhihu-search.json`（权限0600）。不要把密钥放进命令参数、PR、截图或发布包。

```bash
sudo python3 /srv/yanluai/current/scripts/deploy.py configure-zhihu-search --file /etc/yanluai/zhihu-search.json
sudo systemctl restart yanluai-web yanluai-worker
```

配置命令只更新 `/etc/yanluai/workbench.env` 中的知乎凭据，保留其他配置，原子替换后的权限为0600；操作与发布共用互斥锁。一次性上传文件在处理结束后删除；命令不重启服务、不调用外部接口、不充值。已运行的网页和worker在重启后才加载新凭据。后续发布沿用该私有环境文件。

验收时先使用有效工作台账号确认知乎来源不再返回 `not_configured`，再做一次仅知乎来源的小样本搜索，核对标题、摘要和知乎原文链接。接口会先查询免费额度，额度耗尽时返回 `quota_unavailable`。摘要仍标记为 `excerpt_only`，不能视为已读完整正文。服务鉴权失效需要管理员处理，不要求学生个人扫码。回退时管理员移除该环境变量并重启上述两个服务；保留其他配置及用户数据。

本地体验版曾用已有凭据取得3条摘要；这一证据不代表生产已配置，线上需在合入、配置与重启后另验。

配置提示验收：桌面和窄屏选择仅知乎来源并发起检索。凭据缺失或失效时应显示平台配置提示，不出现个人扫码要求；有效配置后核对摘要标识、标题与原文链接。界面截图为辅助展示，不作为生产凭据或真实查询证据。
