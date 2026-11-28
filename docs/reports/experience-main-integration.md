# 经验搜集主线整合候选
2026-11-28。隔离副本 D:/ChatGPT/保研agent/outputs/experience-main-integration；原预览和18196未修改。

完整输入快照 de361ba2cc 保存在 codex/experience-preview-snapshot，含源a0634e60b8和全部未提交澄清/核验/记忆文件。全量22冲突合并快照840a4d9093仅供审计，不能直接发布。

可审分支 codex/experience-search-main 直接从main ef4a012980建立，没有带入上述旧历史。只取经验session、进度、追问换题、澄清、官网院系确认与本人记忆、结果卡和必要原任务恢复。/research默认新入口，导师范围继续旧ResearchForm，旧task详情沿用main。消息速递、公告、收藏夹布局和QQ退役不属于本批。

#118 head f29200afd86b61a1033130864ac09fbb967b9e3f仍开放。本批没有修改小红书原链读取/规范化实现，不声称依赖它已经解决外链。结果展示文件可能同点冲突，合并时保留#118的完整原URL。#91的平台状态接口不在本批，独立可合。个人会话和恢复API沿用main已合#72，Web额外为经验轮次注入retain_login_recovery。只有明确登录中断保留证据任务，其余成功/失败清理。

验证：新后端22通过，main信息搜索/队列/微信65通过；含Web批次127通过，唯一失败为Windows创建symlink权限1314（未修改对应实现）。另修正了独立迁移中的知乎quota_lock、微信私有正文属性和异常recovery_task_id，并保留主线个人浏览器正文需核对标识。TypeScript/build、api生成/契约、21前端及3澄清单测通过。正常/research入口由实际FastAPI round和memory路由/SQLite加受控模型/来源在1440/375通过追问、分页不新搜、换题、失败终态、刷新、术语/时间/官网名称确认持久化。截图var/experience-proof。小红书扫码恢复是模拟API浏览器；本次无真实网络模型或真人扫码。

待独审：新的默认入口意味着主线旧ResearchForm浏览器脚本需确认预期兼容路径；本轮未声称全仓CI完成。FOLLOWUPS.md保留原实现任务说明。本文件为固定候选审查入口，不是上线记录。
## 独审修复
分源timeout/异常改为独立source_blocked，其他成功来源保留。SQLite旧库自动加claim列，每次领取uuid，progress/done/failed均要求当前running+claim；四反例覆盖单源超时/报错、180秒后新领取完成再放行旧成功/旧异常，全部通过。经验新测试共26通过。换题在点击提交进入准备阶段即清旧结果并显示新题，延迟prepare期间两屏验证零旧卡和正确新题。旧mode/source显式链接继续ResearchForm，六组合浏览器通过。正常经验/澄清持久浏览器两屏再通过，10扫码UI场景通过。工作流新增经验/澄清与恢复脚本。#118预演实际仅UnifiedSearchPage.tsx冲突。
