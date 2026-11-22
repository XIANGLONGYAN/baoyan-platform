# 申请模块扩展页面验收

2026-11-18，本地真实FastAPI／SQLite与独立headless Chrome，全部账号、学校、材料和记录为合成数据，无模型或外部采集调用。

主流程10组、异常流程4组及排序冲突恢复3项通过。桌面1280×900，手机375×812；已查看截图，375px检查、任务和日历无整页横向溢出。页面加载、保存成功／失败、空数据、刷新恢复、双账号隔离、旧项目保存和原日历标记共存均有实际操作。完整范围和未覆盖项见[验收报告](../../reports/application-expansion-2026-11-18.md)。

| 页面 | 桌面 | 手机 |
| --- | --- | --- |
| 历史版本检查 | [查看](readiness-desktop.png) | [查看](readiness-mobile.png) |
| 项目任务与延期 | [查看](tasks-desktop.png) | [查看](tasks-mobile.png) |
| 日历原标记与新增任务 | [查看](calendar-desktop.png) | [查看](calendar-mobile.png) |
| 排序冲突后读取最新并重新保存 | [查看](preferences-desktop.png) | 沿用模块单列表单布局 |
| 依据撤回与旧版保留 | [查看](events-desktop.png) | 已检查模块布局；未单独保存此视图手机截图 |

![历史版本检查](readiness-desktop.png)

![任务手机页](tasks-mobile.png)
