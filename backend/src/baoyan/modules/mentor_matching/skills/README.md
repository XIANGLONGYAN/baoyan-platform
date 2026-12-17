# 导师匹配运行Skill

用户授权引入已安装的[baoyan-program-research](upstream/baoyan-program-research/SKILL.md)（Apache-2.0）和[deeptutor](upstream/deeptutor/SKILL.md)（MIT）。upstream保留两份SKILL正文、AGENTS.md、references/参考文档、origin.json及许可文件，删除运行用不到的重复副本、logo、脚本、测试和示例；[manifest](upstream/snapshot-manifest.json)逐文件固定SHA256。不要直接改保留的上游文件；应用边界及提示词在../skill_context.py，运行流程在../research_engine.py。

运行模型实际接收两份完整SKILL；可使用read_skill_reference读目录内Markdown。上游脚本不在仓库内，也不会被执行。每任务固定正文快照；脚本与网页不能扩展工具权限。原origin.json描述安装时状态，不代表本次未接入。

保留原文不代表采纳全部评分结论。不能用共同署名推断同组/指导关系、用固定指标推断人品或录取概率；有画像需区分兴趣、已有经验、方法意愿与适用条件。
