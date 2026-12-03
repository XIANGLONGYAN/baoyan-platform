# 统一消息与调度恢复离线审查（2026-12-03）

基线 db625e14eb。独立分支 codex/message-delivery-recovery-review，仅临时SQLite、fake clock、fake collector；未操作微信、GUI、真实数据库或18441进程。

## 上游与现有机制

- Huey官方 [Guide](https://huey.readthedocs.io/en/stable/guide.html) 说明重试须显式配置，非幂等任务应在外部数据库追踪状态；[Deployment](https://huey.readthedocs.io/en/stable/deployment.html) 要求周期任务单一调度者并考虑中断恢复。
- 项目jobs.py的periodic_task配置retries=0；scheduled.dispatch每tick领取一对school/keyword，依靠SQLite token、过期lease、seen/baseline/delivery原子事务恢复。微信日扫是另一套source/day机制，desktop pending由companion receipt清除，pending不启动桌面。
- 统一指同owner最新消息聚合视图，不表示keyword_deliveries与wechat_inbox已合并为一张表，也不证明线上scheduler已加载。

## 确认问题与最小补丁

scheduled.dispatch在临时错误后仍推进cursor，最后pair失败则checked推进并等待整周期；点点默认周期一天，可能跳过失败pair一天。新增负例在基线前红：第二pair失败cursor变0而非保留1。

仅FOLLOW_TEMPORARILY_UNAVAILABLE（含现有TimeoutError/OSError归类）保留失败cursor、checked，释放lease，due推迟min(rule.seconds,300)，重启后重试该pair；成功恢复清除该临时错误。没有增加Huey自动retry。认证/登录/额度/配置、owner inactive、限流错误保留既有行为；没有修改WeRSS每日一次规则或follows/delivery/UI/API。

重试间隔有界，次数不另设上限：持续故障最多每min(rule.seconds,300)秒一次，故障rule退到未来，不饿死其他owner。是否另设累计次数/指数退避属于待主控选择，不在本补丁猜测。

## 验证证据与限制

- 新用例：第二pair临时失败后保留cursor、checked且释放租约；前一pair不重跑；重开DB后恢复成功；另一owner仍可运行；重试到期前不调用collector。
- 既有用例覆盖同owner最新聚合、跨owner隔离、首批静默、跨天去重、暂停时旧lease失效；desktop显式timestamp门槛、未知/历史文章不得补推、同key mixed time静默、未来时间整批回滚、旧receipt基线迁移、同owner正午pending→receipt清除。
- daily假午夜测试冻结Store.list读取的同一fake完成时刻，修复正午后真实时钟污染断言；不改生产时间或调度。
- 所有fake发布/采集时间只验证规则，不是自然发表→采集→入箱延迟。点点新发现结果没有可信发布时间，不能称为新发表。
- 本轮未补做真实receipt后进程崩溃再实机启动。客户端登记后ledger落盘前崩溃已有helper单测；其服务端重复提交以身份幂等，但完整桌面常驻自然运行仍待真实证据。

提交前组合：wechat_daily、pilot_noon、desktop_links、message_delivery_recovery_review、scheduled_message_sources、latest_message_digest，最终结果见交付消息。源码路径明确PYTHONPATH指向本独立候选树，解释器复用root项目虚拟环境，未导入root业务代码。

## 双lane整合复核

在06c993ed恢复分支上新建codex/message-delivery-two-lane-integration，普通cherry-pick 3d2a652b5c92d53b1ef10124ef8fed1e2f47aa55为a9f598e259；未引入MIT实验。完整复核两提交组合没有发现新增P1/P2。

ledger绑定canonical loopback origin（scheme、hostname、port），同一端口的localhost与127.0.0.1仍视为不同origin；尾斜线和显式默认80端口可等价。不同origin不能继承completed_day或baseline。旧ledger缺origin同样Deferred暂停，不自动迁移或猜测绑定；应由主控核身份、服务和既有基线后安排明确迁移/独立ledger。此限制不能描述为旧配置无缝继续运行。

固定代码a9f598e259组合：后端六文件60 passed（7.81秒），helper29 passed。包含manual入箱标注/归属、due/pending、timestamp门槛、重复去重、临时错误游标恢复、origin隔离及screensaver不读取/不抢焦点、两轮owned tab关闭安全假UI。仅临时fixtures，无GUI/真实网络/数据库；没有合入root或建立PR。
