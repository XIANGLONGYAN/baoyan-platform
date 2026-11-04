# research-mentor

## 科研导师

像导师一样按阶段带着做科研：选题评估、文献调研、实验设计、实验记录、论文写作、投稿和回复审稿意见。每个阶段有文档模板和检查清单，脚本显示当前所处阶段和下一步，并在实验日志中自动记录代码版本和配置。

**适用场景**

- 找研究方向、评估一个想法值不值得做
- 设计实验、整理实验记录
- 规划论文结构、准备投稿
- 回复审稿意见
- 科研卡住了不知道下一步做什么

**包含内容**

| 文件 | 作用 |
| --- | --- |
| `SKILL.md` | 技能主文件，WorkBuddy 据此判断何时调用、如何执行 |
| `references/` | 按需读取的参考资料 |
| `scripts/research_project.py` | init 建立 7 个阶段文档；status 显示各阶段完成度和接下来最该做的 3 件事；log 追加实验记录（时间、git 版本、配置哈希、结果） |
| `assets/templates/` | 选题卡、文献矩阵、实验计划、实验日志、写作大纲、投稿清单、审稿回复 7 个模板 |

**安装**

- WorkBuddy / SkillHub：上传 `research-mentor.zip`（压缩包顶层即 `SKILL.md`）。
- 手动：解压到 `~/.workbuddy/skills/research-mentor/`（Windows：`%USERPROFILE%\.workbuddy\skills\research-mentor\`）。

**依赖**：Python 标准库；git 可选（记录代码版本）

**测试情况**：在测试项目上验证：阶段完成度统计正确，能识别当前阶段并列出下一步；实验日志正确记录 git 提交号并标出未提交的修改。

**许可**：MIT。
