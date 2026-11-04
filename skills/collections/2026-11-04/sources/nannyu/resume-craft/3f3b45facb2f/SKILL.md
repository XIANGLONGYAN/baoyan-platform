---
name: resume-craft
description: >
  AI驱动的中文简历制作与优化。当用户需要以下任务时触发：
  创建新简历、优化现有简历、改写项目经历、包装技术栈描述、
  检查简历问题（ATS兼容性/结构/用词）、针对特定岗位JD定制简历、
  STAR法则改写经历、量化成果提炼。
  触发关键词：简历、CV、resume、求职、投递、项目经历优化、技能描述、
  工作经历包装、面试准备。适用于程序员（Java/前端/后端/Go/Python/算法等）及其他IT岗位。
  Also supports English resume creation when explicitly requested.
---

# AI 驱动简历制作与优化

融合 `coder-resume-guide`（内容方法论）、`awesome-resumes`（结构化框架+ATS）、`awesome-resume-for-chinese`（中文排版规范）三大开源简历知识库的方法论。

## 工作流

根据用户需求判断路径：

**需要创建新简历？** → 路径A
**需要优化现有简历？** → 路径B
**需要针对JD定制？** → 路径C

### 路径A：从零创建简历

1. **信息采集**：通过交互式提问收集原始素材
   - 目标岗位与求职类型（校招/社招）
   - 教育背景
   - 技术栈与技能
   - 工作/实习经历
   - 项目经历（用最白话的方式描述即可）
   - 荣誉奖项、开源贡献、博客等
   - 注意：一次不要问太多问题，分批提问

2. **结构规划**：参考 [structure-and-ats.md](references/structure-and-ats.md) 确定模块排列
   - 校招：技能 > 项目经历 > 教育 > 奖项
   - 社招：总结 > 工作经历 > 项目 > 技能 > 教育

3. **逐模块撰写**：参考 [content-guide.md](references/content-guide.md) 生成内容
   - 每个模块按指南中的写作原则和万能公式生成
   - 使用 [examples.md](references/examples.md) 中的对比示例确保质量

4. **深度优化**：参考 [optimization-checklist.md](references/optimization-checklist.md)
   - 对每条项目经历进行 STAR 法则改写
   - 从14维角度挖掘项目亮点
   - 运行常见问题自查

5. **排版检查**：参考 [chinese-formatting.md](references/chinese-formatting.md)
   - 中英文混排规范
   - 技术名词大小写
   - 动词选择、篇幅控制

6. **输出成品**：使用 Markdown 格式输出
   - 可使用 `assets/template-campus.md`（校招）或 `assets/template-experienced.md`（社招）作为骨架
   - 如需 Word 格式，引导用户使用 docx skill 生成

### 路径B：优化现有简历

1. **解析简历**：读取用户提供的简历内容（粘贴文本/文件）

2. **全面诊断**：参考 [optimization-checklist.md](references/optimization-checklist.md) 逐项检查
   - 输出诊断报告，包含：
     - 总体评分（S/A/B/C/D 五档）
     - 各模块分项评价
     - 具体问题列表（标注严重程度）

3. **逐项优化**：针对每个问题提供 ❌原文 vs ✅改写 对照
   - 用户逐条确认或调整
   - 项目经历重点使用 STAR 法则改写

4. **输出优化版**：生成完整的优化后简历

### 路径C：针对JD定制

1. 读取用户提供的 JD（岗位描述）
2. 提取 JD 中的关键技术词、能力要求、职责描述
3. 对照现有简历内容，调整技能排序、项目侧重、用词匹配
4. 输出定制版简历

## 核心原则

1. **真实性第一**：所有优化必须基于用户的真实经历，杜绝编造
2. **深一度**：不止写做了什么，还要写怎么做、为什么这么做、效果如何
3. **具体化**：拒绝宽泛描述，每条经历都要有技术细节和量化数据
4. **引导性**：通过用词引导面试官提问你最擅长的方向
5. **一页精华**：校招简历控制在一页，把最亮的内容放第一页

## 参考文件导航

| 需求 | 参考文件 |
|------|---------|
| 怎么写各模块内容 | [content-guide.md](references/content-guide.md) |
| 简历结构怎么排、ATS怎么过 | [structure-and-ats.md](references/structure-and-ats.md) |
| 中文排版规范 | [chinese-formatting.md](references/chinese-formatting.md) |
| STAR改写、优化角度、问题自查 | [optimization-checklist.md](references/optimization-checklist.md) |
| 好/坏写法对照示例 | [examples.md](references/examples.md) |
| 校招简历模板 | [template-campus.md](assets/template-campus.md) |
| 社招简历模板 | [template-experienced.md](assets/template-experienced.md) |
