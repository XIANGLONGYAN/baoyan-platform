# 版本与更新规则

- 套件版本：1.0.0
- 法律基准：法释〔2026〕12号
- 公布日期：2026年6月29日
- 施行日期：2026年6月30日
- 本次知识封装、用户流程及自动更新能力日期：2026年7月30日
- 代码真源：本项目 GitHub 仓库
- 安装知识真源：本 Skill 内的 `references/knowledge-base`

## 更新纪律

1. 先在维护者工作区完成法源核验和内容修订。
2. 需要从授权的外部作者库同步时，运行 `scripts/sync_knowledge_base.py --source <目录> --check` 查看差异。
3. 运行 `scripts/sync_knowledge_base.py --source <目录> --sync` 同步。
4. 运行 `scripts/validate_suite.py` 验证八个技能和知识库。
5. 更新本文件的版本及封装日期。

不得直接在六个子技能中复制或维护法律知识正文。

自动更新入口：相邻目录 `../construction-contract-ii-update/SKILL.md`。
