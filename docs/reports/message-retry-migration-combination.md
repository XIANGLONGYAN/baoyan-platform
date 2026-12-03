# 失败恢复与旧账本迁移组合独立验收

2026-12-03；组合代码HEAD 147f4fdda5c5ba1efc7258b0ffa377e47662e162，基线a953c73878。独立分支codex/message-retry-migration-combination，从恢复提交2d00d6f501普通cherry-pick迁移0af04d814与修订acafd41b，得到dc072d6f2b、147f4fdda5。原恢复分支保留。

## 结论与证据

两功能完整组合审查通过，可交总控继续本地验收。未推送/PR、未操作真实服务。完整差异git diff a953c73878 --check通过。

显式PYTHONPATH=C:/Users/13910/.codex/worktrees/wechat-search-cache/ponyfish/backend/src，运行同树uv冻结依赖：

- message_delivery_recovery_review + scheduled_message_sources + wechat_desktop_links + wechat_daily + wechat_pilot_noon + wechat_provider_cache：76 passed（13.92秒）；其中公平性与定时来源25项已包含，桌面测试含手动补收/重复/跨owner。
- unittest discover scripts/tests test_wechat_desktop_companion.py：36 passed（0.387秒）。全部假UI、假HTTP或临时SQLite；没有GUI、实际网络、真实库写或重载。

## 迁移独审

校验当前owner、follow、biz和profile绑定；显式旧receipt的origin/owner/follow/profile/biz与配置一致。长历史快照校验owner/follow/profile/基线及原seen全部包含于完整follow_evidence；24篇测试保留23篇seen，超过API前10预览限制。ledger除新增origin和origin_migration审计外逐字段保持，包含completed_day、seen、retry_after和未知extension。

快照前后hash验证，拒绝-wal/-shm/-journal及WAL头；immutable只读，测试验证无新sidecar、不改变原snapshot或原sidecar bytes。原ledger备份先写临时完整bytes并fsync，再硬链接发布，不替换已有备份；冲突备份保留并拒绝迁移。覆盖flush中断、发布后中断、遗留部分temp、ledger原子替换前后中断，重跑后原seen/完整bytes不丢、幂等第二次不改文件。恢复后同日run_once不发batch，次日发送由假服务幂等回执证明不重建基线；真实服务不重复投递仍由后端隔离测试支持，未冒充实机验收。

## 信任边界

调用者必须提供来自正确origin、此前留存且可信的receipt与一致SQLite备份。receipt字段相等、用户自行给出的hash和源码声明不能证明其来源真实性；此实现没有签名或外部认证历史origin。当前owner API归属与snapshot绑定检查是附加验证，不替代上述证据。无可核验原receipt就应拒绝猜迁移；未执行任何真实旧账本迁移。

文件系统需支持同目录原子replace及硬链接，当前Windows临时目录实测通过；不支持则显式失败，不退回覆盖备份。进程中断恢复已测，未声明任意硬件断电后的目录fsync持久性。

恢复状态机正常周期与失败pair重试分开持久化，重试成功不提前重扫健康组；同规则首pair持续失败、其他owner/channel公平性、scope修改/停用/账号暂停/lease替换安全及重复去重均有测试。短重试限于既有临时错误，平台限制不借此绕过。
