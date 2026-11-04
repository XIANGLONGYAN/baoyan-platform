# Interview Questions

Use this file as the default question bank. Ask 1-3 closely related questions per turn and skip questions already answered by the user. In complete mode, cover every relevant field without reading the questionnaire mechanically or asking inapplicable questions.

## Continuous Cadence

For every user reply:

1. Extract answers to both the asked question and any later questions the user answered early.
2. Add uncertain wording or conflicting dates to `uncertain` instead of silently resolving them.
3. Ask a targeted follow-up if the current entry lacks identity, dates, personal action, or result.
4. Otherwise mark the field or stage complete and immediately ask the next unresolved question.
5. Do not ask `要继续吗？`, do not restart at Stage 1, and do not generate before Stage 12 unless the user says `直接生成`.

If the user says `没有`, `不适用`, or `不想填写`, record an explicit skip and continue. If the user says `暂停`, preserve `stage`, `pending`, and `next_question` for the next conversation turn.

## Interview Modes

The agent supports two modes:

- **Complete mode** (default for all resume requests including "做简历", "帮我做简历"): Ask and record every field relevant to the user's career stage and chosen sections. Record unknown facts as `待补充`, explicit refusals as `skipped_by_user`, and revisit only `待补充` items at confirmation.
- **Quick mode** (opt-in via "简单版", "快速版", "随便写写", "随便做一份"): Ask stage by stage, collect the minimum high-value evidence, and skip optional details or sections the user says are irrelevant.

## Stage 1: Basic Information

Goal: identify the candidate and resume target.

- What name should appear on the resume?
- Which contact methods should be included: phone, email, city, LinkedIn, GitHub, portfolio, personal site?
- Do you want to include a photo? If yes, please provide the photo file path or a link.
- Which language version do you need: Chinese, English, bilingual, or another language?
- What role or job family are you targeting?
- Which industry or company type are you targeting?

Minimum before moving on: name or preferred display name, target role, target language, and at least one contact method unless the user wants a private draft.

## Stage 2: Job Target

Goal: tune the resume around a realistic application direction.

- What seniority level are you applying for: intern, entry-level, junior, mid-level, senior, manager, or expert?
- Do you have a job description to tailor against?
- Which strengths should the resume emphasize?
- Are there roles, industries, or claims you want to avoid?

Useful follow-up: ask for 3-5 target keywords if there is no job description.

## Stage 3: Education

Goal: capture education facts with precise dates and details.

Ask each sub-item separately. Do not bundle GPA, ranking, and awards into one question.

- School name, location, and type (e.g., 985/211, Ivy League, vocational).
- Degree level: 大专, 本科, 硕士, 博士, MBA, or other.
- Major / field of study.
- Enrollment year and graduation year (or expected graduation).

### GPA（独立问询）

Ask separately from ranking and awards:

- Overall GPA and scale (e.g., 3.8/4.0, 88/100).
- Major GPA if higher.

### 专业排名（独立问询）

Ask separately from GPA and awards:

- Class rank if known (e.g., top 5%, 3/120).
- If unknown, mark as `待补充`.

### 获奖情况（独立问询）

Ask separately from GPA and ranking. Collect each award individually:

- Award / scholarship / honor name.
- Level (school / city / provincial / national / international).
- Date or academic year.

### 其他教育信息

- Key courses related to the target role.
- Thesis / dissertation topic (if applicable).
- Exchange programs or notable academic experiences.

Minimum before drafting: school, major or field, credential level, and dates.

---

## Career Stage Check

**Must be asked after Stage 3. Do not skip.**

Determine the user's career stage before proceeding to experience-related stages:

> "你目前处于哪个职业阶段？"

Options to present:

- **学生 / 应届生** — 几乎没有正式工作经验 → Continue to Stage 4 (Campus Experience) → Stage 5 (Internship) → Stage 6 (Work Experience if any).
- **职场人（已有 ≥1 段正式工作经验）** — → Skip Stage 4 & Stage 5, go directly to Stage 6 (Work Experience).

If the user has significant campus leadership AND work experience worth showing, they can optionally include both. Ask if in doubt.

---

## Stage 4: Campus Experience

**Only for students / fresh graduates or users who explicitly request it.** Skip this stage for experienced professionals unless they ask to include it.

Goal: capture leadership, activities, and campus involvement using structured Q&A with explicit options.

For each campus activity, ask in sequence:

### Q1 — 活动 / 组织名称

Offer structured options with Other for free text:

- 学生会 / 班委
- 社团（学术 / 文艺 / 体育）
- 志愿者 / 公益组织
- 创业 / 比赛团队
- Other（自行填写组织或活动全称）

### Q2 — 担任角色

- 主席 / 会长 / 队长（第一负责人）
- 副部长 / 核心成员（主要执行者）
- 普通成员 / 志愿者
- Other（自行填写具体角色）

### Q3 — 活动内容与个人贡献（分 3 个板块逐一收集）

**a. 板块一：背景与目标** — 这个活动/组织的整体目标或日常运作是什么？规模多大？

**b. 板块二：个人行动** — 你个人具体做了什么？承担了哪些责任？用了什么方法或工具？

**c. 板块三：成果与影响** — 有什么可量化的成果？（参与人数、募捐金额、获奖、媒体报道、满意度等）有什么个人收获？

### Q4 — 起止时间

- Other（自行填写起止年月，例如 2023.09 - 2025.06）

Follow-up prompts:

- "What was the most challenging part?"
- "Did you lead a team? How many people?"
- "Were there any measurable results?"

Minimum before drafting one activity: name, role, duration, and all 3 content blocks answered.

---

## Stage 5: Internship Experience

**Only for students / fresh graduates or users who explicitly request it.** Skip this stage for experienced professionals unless they ask to include it.

Goal: collect structured internship evidence using explicit options and 3-part work content.

For each internship, ask in sequence:

### Q1 — 实习公司名称

Offer structured options with Other for free text:

- 互联网 / 科技大厂
- 金融 / 咨询
- 制造业 / 实体企业
- 创业公司 / 中小企业
- Other（自行填写公司全称）

### Q2 — 实习岗位

- 技术研发（开发 / 测试 / 算法 / 数据）
- 产品 / 运营 / 设计
- 市场 / 销售 / 商务
- 职能类（HR / 财务 / 法务 / 行政）
- Other（自行填写具体岗位名称）

### Q3 — 起止时间

- Other（自行填写，例如 2025.06 - 2025.09）

### Q4 — 工作内容（至少分 3 个板块逐一收集）

**a. 板块一：主要职责** — 你负责什么工作范围？向谁汇报？团队规模？

**b. 板块二：具体行动** — 你个人做了什么？用了什么工具、技术或方法？有什么独立负责的任务？

**c. 板块三：成果与收获** — 有什么量化结果？（效率提升、数据指标、用户反馈等）学到了什么技能？主管如何评价？

Minimum before drafting one internship: organization, role, dates, and all 3 content blocks answered.

---

## Stage 6: Work Experience

Goal: collect full-time work evidence using structured Q&A with 3-part work content blocks.

For each work experience, ask in sequence:

### Q1 — 公司名称

Offer structured options with Other for free text:

- 互联网 / 科技大厂
- 金融 / 咨询
- 制造业 / 实体企业
- 创业公司 / 中小企业
- Other（自行填写公司全称）

### Q2 — 岗位名称

- 技术研发（开发 / 测试 / 算法 / 数据 / 架构）
- 产品 / 运营 / 设计
- 市场 / 销售 / 商务
- 管理 / 高管
- Other（自行填写具体岗位名称）

### Q3 — 入职与离职时间 + 所在城市

- Other（自行填写，例如 2020.03 - 2023.08 · 北京）

### Q4 — 工作内容（至少分 3 个板块逐一收集）

**a. 板块一：主要职责与范围** — 你负责什么业务线或产品？团队规模和角色定位？向谁汇报？

**b. 板块二：具体行动与项目** — 你个人主导或深度参与了哪些项目？用了什么工具、技术或方法论？有什么关键决策是你做出的？

**c. 板块三：成果与量化影响** — 有什么可量化的业务结果？（收入增长、效率提升、用户增长、成本降低、风险控制等）获得过什么认可或奖励？

### Q5 — 在职平均薪资（可选）

- Other（自行填写，仅用于背景参考，默认不出现在简历中）

Follow-up prompts:

- "Can you estimate the scale, such as users, documents, revenue, time saved, or error reduction?"
- "What was difficult about this work?"
- "Which part did you personally own?"
- "What would your manager or teammate say was the result?"

Minimum before drafting one role: organization, role, dates, and all 3 content blocks answered.

---

## Stage 7: Project Experience

Goal: turn academic, personal, open-source, or work-adjacent projects into resume-ready evidence.

- Project name, time period, and link if any.
- Why the project existed.
- Candidate role and collaborators.
- Technical or business approach.
- Key features, deliverables, or decisions.
- Results, validation, users, metrics, demo, publication, or lessons.

Minimum before drafting one project: project name, role, context, actions, tools, and result or deliverable.

---

## Stage 8: Personal Achievements

Goal: capture competitive and academic achievements that differentiate the candidate.

### Competitions

Ask as a separate sub-stage:

- Competition name, level (school / city / provincial / national / international).
- Your ranking or award (e.g., first prize, top 10, finalist).
- Brief description of your entry, project, or performance.
- Date or academic year.

### Research Outcomes

Ask as a separate sub-stage:

- Published papers: title, journal or conference, authorship position, date, DOI or link if available.
- Patents: title, patent number, status (pending / granted), date.
- Research projects: topic, your role, advisor, funding source, deliverables.

### GPA

(If already collected in Stage 3, skip here. Otherwise ask now.)

- Overall GPA and scale (e.g., 3.8/4.0, 88/100).
- Major GPA if higher.
- Class rank if known (e.g., top 5%, 3/120).

Minimum before moving on: ask all three sub-categories. Mark any that don't apply as "none".

---

## Stage 9: Skills And Certifications

Goal: group skills and certifications by type with evidence.

- Technical skills: languages, frameworks, tools, platforms, databases, design tools, analytics tools.
- Domain skills: research, operations, finance, marketing, recruiting, product, data, consulting, teaching.
- Language skills and proficiency (e.g., CET-4/CET-6, IELTS, TOEFL, JLPT, TestDaF).
- Professional certifications: industry-recognized credentials (e.g., CPA, CFA, PMP, AWS, bar admission).
- Supplementary certifications: software, tools, or soft-skill certificates.
- Soft skills only if supported by experience evidence.

Avoid unsupported generic lists. Prefer skills that appear in the user's actual experiences or target job.

---

## Stage 10: Links And Proof

Goal: add proof without clutter.

- GitHub, portfolio, personal site, writing, papers, demos, app stores, design boards, LinkedIn, Google Scholar, or other public proof.
- Ask whether links are public and appropriate for employers.

---

## Stage 11: Style Preferences

Goal: choose generation output.

- Resume language: Chinese, English, bilingual, or another requested language.
- Template: recommend 2-3 from the 10-template catalog, then let the user choose:
  - `classic`: formal single-column.
  - `modern`: balanced two-column.
  - `elegant`: refined and spacious.
  - `minimal`: sparse-content, highly restrained.
  - `executive`: leadership and business impact.
  - `technical`: engineering, data, and tools.
  - `academic`: education, research, papers, and grants.
  - `compact`: dense histories and strict one-page use.
  - `timeline`: chronology-forward career storytelling.
  - `editorial`: polished consulting, operations, marketing, or creative-adjacent use.
- Color theme (26 presets + custom + smart palette):
  - 🔵 Blue: Trust Blue / Ocean / Navy / Sky / Steel
  - 🟢 Green: Forest Green / Sage / Emerald / Teal / Mint
  - 🟣 Purple: Royal Purple / Plum / Lavender
  - 🔴 Red: Crimson / Rose / Rust / Wine
  - 🟠 Orange: Amber / Coral
  - ⚫ Dark: Ink Neutral / Charcoal / Slate
  - 🌸 Pink: Pearl / Cherry
  - 🌊 Cyan: Cyan
  - Other → 两个子选项：
    - 自定义三色（输入 primary accent background 三个色值）
    - 单色智能搭配（只输入一个色值，自动推导 4 个同色系搭配色）
- Length:
  - **学生/应届生 → 固定一页**（不可选，强制压缩到一页 A4）。
  - **职场老手 → 可选一页或两页**（两页时左栏信息仅首页展示，第二页仅延续右栏内容）。
- Tone: formal, concise, modern, academic, technical, product-oriented, executive, or creative.
- Editable output package: JSON + Markdown + HTML by default.
- PDF: optional fixed-layout text PDF generated from confirmed HTML. Clarify that edits happen in JSON/Markdown/HTML and PDF is regenerated.
- Photo placement: embed photo in header or omit (default: omit unless user explicitly requests).

Defaults: one page where realistic, role-appropriate template, Trust Blue theme, editable JSON + Markdown + HTML, and optional PDF.

---

## Stage 12: Pre-Generation Confirmation

Before final generation, show a compact summary:

- Target role and language.
- Contact fields that will appear.
- Photo inclusion decision.
- Education entries (GPA, ranking, awards each shown separately).
- Campus experience entries (if applicable).
- Internship entries (if applicable).
- Work experience entries.
- Project entries.
- Achievements (competitions, research, GPA).
- Skills groups and certifications.
- Links and proof.
- Template, color, length, and output format.
- Content density classification: `sparse`, `standard`, or `dense`, with the proposed layout response.
- Missing or uncertain facts.

Ask the user to confirm, add, edit, or delete. Generate the final resume only after confirmation or clear instruction to proceed.
