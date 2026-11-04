# Resume Structure

Use this structure as the internal working model. The final resume can be Markdown or HTML, but the agent should reason with structured data first.

## Working Data Model

```json
{
  "profile": {
    "name": "",
    "headline": "",
    "photo": "",
    "location": "",
    "contacts": {
      "phone": "",
      "email": "",
      "linkedin": "",
      "github": "",
      "portfolio": "",
      "website": ""
    },
    "target_role": "",
    "target_industry": "",
    "language": "zh-CN"
  },
  "summary": [],
  "education": [
    {
      "school": "",
      "location": "",
      "degree": "",
      "major": "",
      "enrollment_year": "",
      "graduation_year": "",
      "gpa": "",
      "gpa_scale": "",
      "class_rank": "",
      "key_courses": [],
      "honors": [],
      "thesis": ""
    }
  ],
  "campus_experience": [
    {
      "organization": "",
      "role": "",
      "start_date": "",
      "end_date": "",
      "description": "",
      "contributions": [],
      "outcomes": []
    }
  ],
  "internships": [
    {
      "company": "",
      "title": "",
      "start_date": "",
      "end_date": "",
      "responsibilities": [],
      "tools": [],
      "outcomes": []
    }
  ],
  "experience": [
    {
      "company": "",
      "title": "",
      "location": "",
      "start_date": "",
      "end_date": "",
      "responsibilities": [],
      "actions": [],
      "tools": [],
      "outcomes": [],
      "salary": ""
    }
  ],
  "projects": [
    {
      "name": "",
      "role": "",
      "period": "",
      "link": "",
      "context": "",
      "approach": "",
      "deliverables": [],
      "results": []
    }
  ],
  "achievements": {
    "competitions": [
      {
        "name": "",
        "level": "",
        "ranking": "",
        "description": "",
        "date": ""
      }
    ],
    "research": [
      {
        "title": "",
        "type": "",
        "venue": "",
        "authorship": "",
        "date": "",
        "link": ""
      }
    ],
    "gpa": {
      "overall": "",
      "major": "",
      "scale": "",
      "rank": ""
    }
  },
  "skills": {
    "technical": [],
    "domain": [],
    "languages": [],
    "professional_certs": [],
    "supplementary_certs": []
  },
  "links": [],
  "style": {
    "template": "modern",
    "colors": {
      "primary": "#1F4E79",
      "accent": "#4F8CC9",
      "background": "#F7FAFC"
    },
    "length": "one-page",
    "content_density": "standard",
    "tone": "concise",
    "output": ["json", "markdown", "html"],
    "include_photo": false
  },
  "interview_state": {
    "mode": "complete",
    "stage": 1,
    "status": "interviewing",
    "pending": [],
    "next_question": "",
    "skipped_by_user": [],
    "revision": 0
  },
  "uncertain_facts": []
}
```

## Page Count Rules（页数规则 · 最高优先级）

**THIS IS A HARD RULE. DO NOT DEVIATE.**

- **学生 / 应届生** → **强制一页 A4**。无论内容多少，必须压缩到一页。通过缩小字号、缩减行距、精简表述来实现，不允许换页。
- **职场老手（正式工作经验 ≥ 1 段）** → 可选两页，但布局格式沿用一页的左右分栏样式。若选两页：第二页不需要重复左栏（照片、自我介绍、教育），仅延续右栏内容。
- **判断依据**：Career Stage Check 的结果决定页面数。学生走 Stage 4+5 → 一页。职场老手走 Stage 6 → 可酌情商议一页或两页。

**Implementation**: Match layout density to verified content volume. Do not force every resume to cover an arbitrary percentage of page height. A sparse but deliberate page is better than inflated claims or extreme spacing.

## Section Order

### Left Column（左栏）

Left column contains personal identity + quick reference. Fixed order:

1. **Photo**（照片）
2. **Name + Headline**（姓名 + 自我介绍）
3. **Contact**（联系方式）
4. **Education**（教育 · 简洁块）— compact: school, degree, major, year, GPA
5. **Skills**（技能）— tags style
6. **Languages + Certifications**（语言 + 证书）

### Right Column（右栏 · 按用户类型动态排序）

**THIS IS A HARD RULE. Order depends on user type from Career Stage Check.**

The universal baseline order is: **校园经历 → 项目经历 → 成果与荣誉 → 实习经历 → 工作经历**

Specific rules by type:

#### 在校生（学生/应届生）
```
1. 校园经历 (Campus)
2. 项目经历 (Projects)
3. 成果与荣誉 (Achievements)
4. 实习经历 (Internship)
```
- **No work experience section.** Even if the student mentioned work-like activities, fold them into internship or campus.

#### 职场老手·少段工作（1-2 段正式经历）
```
1. 项目经历 (Projects)
2. 成果与荣誉 (Achievements)
3. 实习经历 (Internship) — 如有
4. 工作经历 (Work)
```

#### 职场老手·多段工作（≥3 段正式经历）
```
1. 项目经历 (Projects)
2. 成果与荣誉 (Achievements)
3. 工作经历 1 (Work — company A)
4. 工作经历 2 (Work — company B)
...
```
- 不同公司分开展示，每段为独立 item
- 实习经历如有多段，可放入 internship 或融入 work

#### 职场老手·无科研成果版
```
1. 项目经历（大致目前负责的项目）
2. 阶段性成果（可拿出来说的成就/结果）
3. 工作经历
```

### Content Density Rule（内容量自适应）

Classify content after Stage 12 and before template selection:

| Mode | Practical signal | Layout response |
| --- | --- | --- |
| `sparse` | 0-2 substantial experience/project entries or fewer than about 6 evidence bullets | Prefer `minimal`, `elegant`, or `classic`; use a stronger header, 1-2 columns at most, larger but professional type, compact information groups, and bounded 12-28px section gaps. Keep intentional whitespace. |
| `standard` | 3-5 substantial entries or about 6-14 evidence bullets | Use the selected template's normal grid and spacing. Distribute sections evenly only when gaps remain visually moderate. |
| `dense` | 6+ substantial entries, 15+ evidence bullets, or multi-page senior history | Prefer `compact`, `technical`, `classic`, or `executive`; reduce repeated context, prioritize relevance, and use two pages for professionals when one page harms readability. |

For `sparse` content:

1. Do not use `justify-content: space-between` to push a few blocks to opposite ends of the page. Use `flex-start`, normal document flow, or a vertically centered content group with a maximum gap.
2. Do not lengthen bullets solely to occupy space. Add context, methods, or outcomes only when already supported by interview answers.
3. Move compact education, skills, certifications, and links into visually useful groups instead of leaving an almost empty sidebar.
4. Use header treatment, rules, section labels, and restrained background panels to establish visual weight without decorative clutter.
5. If the page remains short, preserve honest whitespace. Never invent an objective, award, metric, project, or responsibility.

For `dense` content, reduce or reorder before shrinking body text below 10.5px. Preserve readable line height and do not clip overflow.

### Deduplication Rule

Before generating, scan **Projects** and **Achievements** for overlapping content:

- If the same patent, paper, or competition appears in both sections → **keep it only in Achievements**, remove from Projects.
- During Stage 12 confirmation, explicitly flag any detected overlaps.
- If Projects is empty after dedup, omit the section entirely.

## Bullet Writing

Write bullets with action verbs and evidence. Use 2-5 bullets per role, prioritizing relevance to the target job.

Preferred pattern:

`Action + scope/context + method/tool + outcome`

Examples:

- Built a customer feedback dashboard using SQL and Tableau, reducing weekly reporting time from 4 hours to 30 minutes.
- Led 6 volunteers to organize a campus recruiting event for 300+ students, improving attendee satisfaction to 4.7/5.

If no metric exists, use observable outcomes:

- Delivered a working prototype adopted by the project team for user testing.
- Created documentation that became the onboarding reference for new members.

## Interview Modes

### Complete Mode (default)

The default mode for all resume requests. Triggered by "做简历", "帮我做简历", "帮我写简历", "生成简历", or any unspecific resume request. Ask every field relevant to the user's career stage and requested sections. If the user does not know, mark it as `待补充`; if the user declines or the field is inapplicable, record that explicitly and continue.

When complete mode is active:
- Ask every relevant sub-question in small batches.
- Do not move to the next stage until its required relevant minimum is met or explicitly skipped.
- At confirmation, list all `待补充` fields and ask the user to fill or skip them.
- Store the mode in `interview_state.mode: "complete"`.

### Quick Mode (opt-in)

Opt in via "简单版", "快速版", "随便写写", or "随便做一份". Ask stage by stage, collect minimum high-value evidence, and skip optional details. Store the mode as `interview_state.mode: "quick"`.

## Truth And Uncertainty

Do not invent facts. If a fact is plausible but unconfirmed, keep it in `uncertain_facts` and show it during confirmation.

Use placeholders only in drafts, for example:

- `[metric to confirm]`
- `[date to confirm]`
- `待确认：项目用户规模`

Remove placeholders from the final version unless the user explicitly wants a draft with open items.

## Revision Handling

Support edits after generation:

- Add: insert a new role, project, skill, award, or link.
- Change: rewrite tone, language, template, colors, length, target role, or a specific section.
- Delete: remove a section, entry, bullet, contact field, or claim.
- Tailor: reorder and rewrite content for a new job description.

After any material edit, update the working data model before regenerating output.
