# 知乎公开内容搜索

服务端在私有环境设置 `ZHIHU_ACCESS_SECRET` 后可调用 `ZhihuSearch.from_environment()`，未配置时返回 `None`。每个工作进程复用一个实例。

`await source.search(query, count=3)` 请求知乎站内搜索，单次最多 10 条。返回内容 ID、类型、标题、作者、知乎原文链接、创建和编辑时间，以及索引摘要。原文链接保留知乎提供的归因参数，返回对象始终标记 `evidence_level="search_excerpt"` 和 `detail_read=False`。界面可用原文链接让用户复核，证据筛选不能将摘要当作已读原文或已核验公告。

每次调用先查询当日知乎站内搜索剩余免费额度，同一实例串行执行额度查询和搜索。余额不足、状态未知、鉴权失败或接口异常时返回 `ZhihuSearchError`。工作台网页和定时 worker 共用数据目录内的 `zhihu-quota.sqlite3` 锁，将额度查询与搜索放在同一互斥区间。官方额度查询与扣费是不同请求，其他应用如使用同一凭据仍可能同时消耗额度，试点使用独立的官方凭据。适配器仅连接官方 REST 端点，搜索结果指向的链接不由适配器访问。

验证命令 `uv run --project backend --frozen pytest -q backend/tests/test_zhihu_connector.py`。

[站内搜索](https://developer.zhihu.com/docs?key=zhihu_search) · [额度查询](https://developer.zhihu.com/docs?key=quota) · [服务价格](https://developer.zhihu.com/docs?key=billing_price)

关注到收件箱的配置、去重和取消见[定时关注](../information_search/FOLLOWS.md)。已有授权账户和真实结果尚需在部署环境验收。

## 经验问题的直答筛选试验

本地实验默认关闭，自动触发规则待审核。在独立测试进程设置 `BAOYAN_ZHIHU_EXPERIENCE_ZHIDA=1` 后，工作台每次知乎检索对面经、实验室氛围等经验问题可增加一次付费直答调用。政策、时限、纯链接、写作、明确排除或未拆分的研究方向混合问题沿用普通检索。对分句后可单独识别的经验请求，只选经验部分做筛选。常规定时关注仍走原有检索。

经验搜集工作流在本地判断当前问题是否需要搜集新经验。用户继续补例时，沿同一用户和任务的已完成轮次回看，遇到来源限制或无关话题停止。切换院校、学院或研究方向后不沿用之前的经验意图。工作流只把判断结果传给知乎检索步骤，不会为筛选追加历史原问。直答收到的提问仍取自本次平台检索词。

普通站内搜索通过额度检查后，工作台从每条摘要的前 600 字截取原句。至少两条独立候选有可用原句，且有片段符合问题时，再把本次检索词、标题、候选编号和分段发送给直答。面试追问、联系导师和了解组内氛围分别核对，短追问延续当前任务的筛选方向。直答最多选两条，按编号和段号取回原句。若接口回显文字，只接受摘要中逐字存在的内容。保留原有知乎链接、发布者及其余候选。经验搜集按待补读线索展示。

可选等待上限 `BAOYAN_ZHIHU_EXPERIENCE_SECONDS` 默认为 10 秒，允许 1 至 12 的整数。从站内搜索开始计算，仅限制额外直答等待。时间用完就跳过，超时、限流或解析失败时返回普通站内结果。直答返回 429 时，当前客户端依据 `Retry-After` 暂停直答，缺少有效等待时间时暂停 60 秒，普通检索照常进行。取消请求会结束等待，已发出的调用有可能产生费用。

隔离回归可运行 `uv run --project backend --extra api --extra model --frozen pytest backend/tests/test_zhihu_experience.py backend/tests/test_zhihu_connector.py -q`。这些测试拦截网络，不消耗真实额度。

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
