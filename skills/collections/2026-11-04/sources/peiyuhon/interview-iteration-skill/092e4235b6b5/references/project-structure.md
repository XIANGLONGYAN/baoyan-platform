# Project Structure

## Workspace Layout

Use this layout for a Markdown-first interview system:

```text
Interview_System/
├── README.md
├── interview_state.md
│
├── 00_System/
│   ├── Personal_Profile.md
│   ├── Career_Target.md
│   ├── Answer_Framework.md
│   ├── Evaluation_Rules.md
│   └── Workflow_Rules.md
│
├── Project_Library/
│   ├── Project_Name.md
│   └── Another_Project.md
│
├── Projects/
│   └── Company_Role/
│       ├── 00_Project.md
│       ├── 01_Analysis.md
│       ├── 02_Preparation.md
│       ├── 03_Interview.md
│       └── 04_Reflection.md
│
├── Story_Bank/
│   ├── Story_Index.md
│   └── Stories/
│
├── Question_Bank/
│   ├── Question_Index.md
│   └── By_Topic/
│
├── Answer_Bank/
│   ├── Answer_Index.md
│   └── Drafts/
│
└── Progress/
    ├── Skill_Scorecard.md
    ├── Repeated_Patterns.md
    ├── Training_Plan.md
    └── Archive/
        ├── Interviews/
        ├── JD_Analyses/
        ├── Question_Bank/
        ├── Answer_Bank/
        └── Progress_Summaries/
```

## User-Facing Directory Guide

Explain this during `init` before creating files:

- `README.md`: entry guide for how to use the system.
- `interview_state.md`: overall state, active job projects, project context status, and next actions.
- `00_System/`: personal profile, career target, answer rules, evaluation rules, and workflow rules.
- `Project_Library/`: project context worksheets. This is where raw resume projects become interview-ready context.
- `Story_Bank/`: reusable STAR stories extracted from project context.
- `Projects/`: one folder per company and role, containing JD analysis, preparation, interview record, and reflection.
- `Question_Bank/`: reusable high-frequency questions and real interview questions.
- `Answer_Bank/`: reviewed answer drafts that can be reused across roles.
- `Progress/`: repeated weak patterns, skill scorecard, and training plan.
- `Progress/Archive/`: older inactive material summarized out of active state while preserving source history.

## Base System Files

`init` should create only the minimum useful files:

- `README.md`
- `interview_state.md`
- `00_System/Personal_Profile.md`
- `00_System/Career_Target.md`
- `00_System/Answer_Framework.md`
- `00_System/Evaluation_Rules.md`
- `00_System/Workflow_Rules.md`
- `Story_Bank/Story_Index.md`
- `Question_Bank/Question_Index.md`
- `Answer_Bank/Answer_Index.md`
- `Progress/Skill_Scorecard.md`
- `Progress/Repeated_Patterns.md`
- `Progress/Training_Plan.md`

Create `Progress/Archive/` subfolders only when archival is first needed. Do not create archive folders during `init` unless the user asks for the full long-term structure.

Do not create job-specific files during `init`; create them during `new-project`.

## Naming Rules

- Use one folder per job opportunity.
- Keep raw interview transcripts separate from cleaned analysis.
- Keep reusable assets outside job-specific project folders.
- Never overwrite raw files when rewriting answers.
- Prefer date prefixes for interview artifacts: `YYYY-MM-DD_Company_Role_Round.md`.

## Job Project Files

### `00_Project.md`

Track status:

- company
- role
- source
- status
- timeline
- interview rounds
- current priority
- next actions

### `01_Analysis.md`

Keep JD, company notes, product notes, role focus, question prediction, and experience mapping in one readable file.

Include:

- JD source
- company / product notes
- JD decode
- role focus
- experience mapping
- likely questions
- coverage gaps
- preparation focus

Use this template:

```markdown
# 01_Analysis

## 1. JD Source

## 2. Company / Product Notes

## 3. JD Decode
- Role type:
- Top competencies:
- Required signals:
- Nice-to-have signals:
- Repeated themes:
- Scope verbs:
- Hidden risks:
- Unknown assumptions:

## 4. Role Focus
- This role mainly evaluates:
- Likely interviewer concerns:
- What my profile must prove:

## 5. Experience Mapping
| Competency | Best project / story | Fit | Risk | Fix |
|---|---|---|---|---|
|  |  | Match / Partial / Gap / Unknown |  |  |

## 6. Likely Questions

## 7. Coverage Gaps
| Competency | Fit | Current Evidence | Risk | Preparation Strategy | Need To Build |
|---|---|---|---|---|---|
|  | Partial / Gap / Unknown |  |  |  |  |

## 8. Preparation Focus
- Best stories to use:
- Weakest answers to prepare:
- Facts to verify:
```

### `02_Preparation.md`

Keep user-written answers and answer revisions.

Include:

- self introduction
- core questions with strong story coverage
- coverage gaps / no-story questions
- questions to ask interviewer
- last-minute review

Use this template:

```markdown
# 02_Preparation

## 1. Preparation Overview
- Company:
- Role:
- Interview format:
- Top competencies:
- Biggest risks:
- Best stories to use:

## 2. Question Set

### 2.1 Self Introduction / Pitch

### 2.2 Motivation / Role Understanding

### 2.3 Project Deep Dive

### 2.4 Behavioral / STAR

### 2.5 Role-Specific Questions

### 2.6 Product / Business Thinking

### 2.7 Technical / Cross-functional

### 2.8 Coverage Gaps / No-Story Questions

### 2.9 Questions To Ask Interviewer

## 3. Last-Minute Review
```

Use this question block:

```markdown
### Question:

Category:

答案来源类型：
[故事支撑 / 上下文支撑 / 缺口应对 / 反问面试官]

Mapped Story:

Source Context:

Current Evidence:

覆盖状态：
[匹配 / 部分匹配 / 缺口 / 未知]

Strategy:

我的回答：

AI 评审：

优化版本：

Follow-up Defense:

Need To Build:
```

Coverage gaps are important role competencies that the current story bank cannot fully cover. Do not pretend they are matches.

For each gap, prepare an honest strategy:

- Adjacent Bridge
- Hypothetical with Self-Awareness
- Reframe to Strength
- Growth Narrative

Question categories are different from answer source types. For example, a Role-Specific question can be Story-backed, Context-backed, or Gap-handling depending on the user's evidence.

### `03_Interview.md`

Store raw or cleaned interview records:

- date
- round
- format
- interviewer
- transcript
- questions asked
- original answers
- interviewer signals

Use this template:

```markdown
# 03_Interview

## Round 1

### Metadata
- Date:
- Interviewer:
- Format:
- Result:

### Raw Transcript

### Questions Asked

### My Original Answers

### Interviewer Signals
```

### `04_Reflection.md`

Store post-interview learning:

- what interviewers focused on
- what worked
- what did not land
- repeated weak patterns
- answer bank updates
- next training plan

Use this template:

```markdown
# 04_Reflection

## What Interviewers Focused On

## Questions Asked

## Answer Performance

## Repeated Patterns

## Missed Signals

## Answer Bank Updates

## Next Preparation Changes
```
