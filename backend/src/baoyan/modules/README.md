# backend/src/baoyan/modules

按功能组织模块：一个模块的基础接入、完整流程、Skill、接口和使用说明放在同一目录，内部再按职责划分。模块数量与业务边界继续由实际需求确定。

当前已实现：[xiaohongshu](xiaohongshu/README.md)。其中 `connector/` 负责外部工具接入，`research/` 负责查询流程，`skills/` 保存研究方法；API和后台执行可以独立运行，但共用这一份模块代码。

其他子目录仍是历史候选说明，不代表必须实现的模块清单。旧小红书候选说明已归档到 [docs/proposals](../../../../docs/proposals/xhs-research-candidate-2026-10-02.md)，不再作为第二个实现目录。
