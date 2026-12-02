# 公众号主动搜索缓存与冷却保护（2026-12-02）

范围：消息页 `/information-messages/wechat/search`、公众号提供方发现、`wechat-account-lookup`。普通搜索文字规范化，原文 URL 保持大小写与参数；缓存按 owner、操作、查询和相关来源配置隔离，保存 1 小时。提供方命中缓存重新发放该用户可用的 1 小时候选票据。结果不查询或过滤自动投递去重记录。

冷却时有缓存直接返回，无缓存返回现有 WERSS_RATE_LIMITED，先于偏好模型、公共检索及原文请求。发现过程每次 WeRSS HTTP 前检查共享冷却；新 200013 立即写入共享冷却，不被部分结果或公共搜索 fallback 吞掉。相同用户、操作和查询的并发冷请求用持久 900 秒租约阻止重复，异常释放；取租约后再次读缓存。反馈 revision 改变时消息搜索重新计算，避免缓存阻止偏好学习。

验证：以基线 5f4875b24e3ce9e5eacd8e2e51e9d51d20ff33e2 加本补丁运行 test_wechat_provider_cache、test_werss、test_werss_limit_cache_failure、test_wechat_search、test_wechat_delivery、test_wechat_preferences，共 89 passed（21.05 秒）。基线没有 Store.werss_cooldown_until，测试启动器从协作提交 a6aa4f13 的 AST 提取该方法并注入基线 Store；未替换其余调度实现。主控整合时必须运行实际组合源码。测试覆盖缓存过期/重启、owner 隔离、新票据、已有文章仍返回、冷却 miss 零模型/远端调用、每次 HTTP 前 guard、租约异常恢复、查号及消息搜索缓存。两项动态查号身份测试显式绕过缓存，以保留多次变更上游样本的身份核验目的。接口模型无改动，无需重生成类型。

边界审计：原提供方文字发现一次可请求 `/articles`、最多 10 次 `/mps/{id}`、一次 `/mps/search/{query}`，随后再走公共模型搜索/原文读取；此前没有搜索缓存。原文查号 `/mps/by_article` 为一次请求。本补丁不改变批量采集分页，也不增加隐藏重试。follow_api 的 refresh 是偏好学习，不是 WeRSS 手动刷新；新增与 worker 调度由核心协作补丁负责。

独立经验搜集模块 information_search/api.py 的 wechat_sources/build_block 仍是公共搜索/模型路径，未在线程中强行穿透其所有编排调用；不是本消息页 WeRSS 私有会话入口。导入原文及关注文章端点也保留其已有行为。未运行真实 HTTP、读写实际私人库、重启服务或生产发布；真实文章恢复和自然投递仍待现场证据。

## 补修：新增来源与公共搜索返回频控

`/wechat-article-follows` 在任何原文读取之前检查共享冷却；此入口当前采取最小保护，不额外缓存原文 rich dict。原 expected_publisher_id 与 article_key 核验保持。消息主动搜索、查号主请求和公共 fallback 返回真实 WERSS_RATE_LIMITED 时统一持久化共享冷却，fallback 不再吞掉该错误；本地被已有冷却拦截不会延长冷却截止时间。提供方也复用统一 mark_limited。

补修测试增加：新增关注冷却零读取、远端频控首次持久化后二次零读取、消息与查号真实频控持久化。本轮依旧采用上文所述 AST 方法注入测试，需主控实际组合验证。`/imports/article` 为用户明确导入全文的独立公共阅读入口，未做该私有 WeRSS 会话冷却保护，不报告全模块任何 HTTP 均受保护。
补修最终回归：test_wechat_provider_cache、test_wechat_delivery、test_wechat_search、test_wechat_preferences、test_werss，90 passed，22.86 秒。
