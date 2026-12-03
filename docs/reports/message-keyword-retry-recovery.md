# 关键词失败恢复审查

基线 a953c73878；接续保留的未提交实现，未丢弃旧恢复代码。

## 行为

短暂网络失败按(owner,channel,school,department,keyword)保存待重试pair；正常cursor继续推进健康组合。正常周期normal_due独立持久化，重试成功不提前下一正常周期。两者同时到期时交替领取，失败pair不无限占住正常cursor。等待时间为min(配置周期,300秒)，最短规则周期60秒；不是持续紧循环，也不是承诺所有规则至少等5分钟。每次dispatch最多一次外部collector。

保持既有owner/channel/key唯一去重、首成功基线、读写租约。重试中改scope、停规则、账号暂停或lease替换不能写入旧结果。新规则清除旧pending。其他渠道与owner仍可获得调度。

## 验证

显式PYTHONPATH=此工作树backend/src，在本树隔离临时SQLite/假collector执行test_message_delivery_recovery_review.py与test_scheduled_message_sources.py：25 passed（15.06秒）。完整diff及git diff --check已审。

新增负例验证：日周期失败在5分钟后恢复，只重试失败pair；不重扫健康pair、不改变下一正常日周期，重试新增文章仅投一次；同owner另一渠道不被失败规则阻塞。保留测试覆盖永久首pair失败、重启持久重试、其他owner、scope/权限/lease切换。

仅代码/fixture证据，未真实外部请求、登录、GUI、真实库写或重载，不证明自然新增或运行服务已加载。只把FOLLOW_TEMPORARILY_UNAVAILABLE（包括OSError/TimeoutError映射）加入短重试；平台验证/配置/显式上游错误仍遵循正常周期，避免绕过供应限制。
