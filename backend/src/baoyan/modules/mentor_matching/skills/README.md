# 导师匹配运行Skill

用户授权原样引入已安装的[baoyan-program-research](upstream/baoyan-program-research/SKILL.md)（Apache-2.0）和[deeptutor](upstream/deeptutor/SKILL.md)（MIT）。upstream保留全部49个原文件与许可；[manifest](upstream/snapshot-manifest.json)逐文件固定SHA256。不要直接改上游文件；应用边界及提示词在../skill_context.py，运行流程在../research_engine.py。

运行模型实际接收两份完整SKILL；可使用read_skill_reference读目录内Markdown。上游脚本不自动执行。每任务固定正文快照；脚本与网页不能扩展工具权限。原origin.json描述安装时状态，不代表本次未接入。

原样复制不代表采纳全部评分结论。不能用共同署名推断同组/指导关系、用固定指标推断人品或录取概率；有画像需区分兴趣、已有经验、方法意愿与适用条件。
