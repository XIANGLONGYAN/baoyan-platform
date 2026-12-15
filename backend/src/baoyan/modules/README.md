# backend/src/baoyan/modules

按功能组织模块：一个模块的基础接入、完整流程、Skill、接口和使用说明放在同一目录，内部再按职责划分。模块数量与业务边界继续由实际需求确定。

## 按学生任务定位实现

|入口|后端实现|主要前端目录（相对 `frontend/src/modules`）|
|---|---|---|
|工作台|[每日打卡](daily_checkin/README.md)和[申请事项](applications/README.md)|`daily-checkin`，汇总位于 `frontend/src/app/workspace`|
|我的资料|[画像](profile_intake/README.md)、[材料](materials/README.md)、[阅读](reading/README.md)|`profile-intake`、`profile`、`materials`、`reading`|
|导师推荐|[导师服务](mentor_matching/README.md)、[匹配比较](mentor_matching/discovery_api.py)、[导师库](mentor_matching/library/README.md)、[意向](mentor_matching/intents/README.md)、[联系](mentor_matching/outreach/README.md)|`mentor-library`、`mentor-discovery`、`mentor-intents`、`mentor-outreach`|
|信息搜集|[检索](information_search/README.md)、[订阅](message_sources/README.md)、[公告](official_notices/README.md)、[小红书](xiaohongshu/README.md)、[知乎](zhihu/README.md)、[收藏](xiaohongshu/library/README.md)|`information-search`、`information-library`、`information-messages`、`notices`、`xiaohongshu`|
|面试准备|[面试](interview/README.md)|`interview`|
|申请进度|[申请](applications/README.md)|`applications`|

`interviews/`、`mentors/` 和 `planning/` 只有早期候选说明。跨模块交接、工作进程与发布边界见[当前架构](../../../../docs/architecture.md)。上线情况以[验证记录](../../../../docs/project-state.md)为准。
