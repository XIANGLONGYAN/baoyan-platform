# 匹配导师实施路径与首批Skill（2026-12-13）

首批保留1个、新增3个。下载或安装方法Skill并不等于后台已经实现它的能力；外部Skill先固定来源/许可并审查，再将实际运行方法适配到业务模块。

| 顺序 | Skill | 来源 | 当前状态 | 用途 |
| --- | --- | --- | --- | --- |
| 1 | deeptutor | https://github.com/jiadizhunine/deeptutor | 主工作区已安装1.4.1；合作网络方法已适配到业务模块 | 身份/论文核查、共同署名网络，不启用固定评分及人品推断 |
| 2 | screen-admissions-mentors | https://github.com/lvzaixian/baoyan-mentor-skills/tree/main/skills/screen-admissions-mentors | 上轮已下载研究快照，尚未作为宿主Skill启用 | 身份/资格/方向证据合同、渠道覆盖、未知状态 |
| 3 | baoyan-program-research | https://github.com/zouchenzhen/baoyan-program-research-skill/tree/main/skills/baoyan-program-research | 已安装且完整原文接入本地导师匹配运行时 | 年度、项目、学位、资格门槛及跨专业路径 |
| 4 | prepare-mentor-outreach | https://github.com/lvzaixian/baoyan-mentor-skills/tree/main/skills/prepare-mentor-outreach | 上轮已下载研究快照，尚未启用 | 单导师草稿、本人事实、邮箱/附件/版本核对，不发送 |

只需再从两个仓库选择安装三个Skill。暂缓track-mentor-outreach：现有平台有联系记录，不再维护另一份Markdown通信真源；先适配方法再考虑启用。baoyan-mail-skills本地有历史参考，远端不可访问，不作为首批安装项。其他项目多为应用或爬虫，不是直接可安装的宿主Skill。暂不新增OpenAlex数据库Skill，当前功能直接用固定元数据接口；如果后续要通用论文深查，再单独核查可用版本与许可。

实施批次：

1. **合作网络（本轮已实现，本地）**：意向导师详情→选择年份和论文样本上限→官网英文署名/ORCID/代表论文锚点→作者ID独立复核→读取固定作者论文→程序按DOI/Work ID去重、按共同作者ID计数→图/表/共同论文/原文。已有队列、私有库、认证、取消恢复复用；不使用学生画像及私人备注。
2. **匹配证据统一**：稳定导师ID与任职时间、项目/年度/学位关系；screen-admissions-mentors方法适配；公开研究任务摘要由程序隔离私人事实。
3. **可行动比较**：研究问题—对象—方法—成果映射，硬条件/软偏好/未知分离；证据覆盖与匹配分列；先给相关短名单，对关注目标深入。
4. **申请可行性**：baoyan-program-research接现有公告/申请；当前年度门槛及导师招生状态分开；往届去向只作路线线索。
5. **联系准备强化**：prepare-mentor-outreach接现有材料及论文笔记；固定一人一包、事实引用和附件哈希；不自动发送。
6. **培养支持核查与评测**：指导安排询问、实际指导网络、偏好变化对比、关键未知；陌生网站/多学科独立标注，衡量错误身份、错引、相关候选质量、费用和纠错次数。

每一批交付后做对应接口、用户隔离、恢复、真实样本与桌面/窄屏验证，再按PR+rebase流程合入。当前无合入/部署授权，本地实现和上线分开记录。

2026-12-13更新：本地导师匹配优先运行用户确认的baoyan-program-research与deeptutor两套Skill；有无画像共用研究工具，画像分析与最终反馈已接入。其余Skill仍是后续候选，不作为本次安装或运行前置。见[接入报告](reports/mentor-skills-integration-2026-12-13.md)。
