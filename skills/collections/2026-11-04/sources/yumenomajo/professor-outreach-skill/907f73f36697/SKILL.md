---
name: professor-outreach
description: Research prospective graduate advisors and write tailored outreach emails in Chinese or English. Use when Codex needs to draft 导师套磁信, 联系导师邮件, 保研/考研/申博 professor outreach, summarize a target professor's research line from papers or lab pages, align a student's resume or CV to advisor work, or produce subject lines, literature notes, fit bullets, and final outreach drafts from resume materials such as .html, .md, .pdf, or pasted text.
---

# Professor Outreach

## Overview

Research a prospective advisor or PI, map the student's background to the professor's papers, and produce a specific outreach email instead of generic praise. Default to Chinese for domestic professors; switch to English only when the user asks or the context clearly calls for it.

## Quick Start

1. Read the student materials first.
2. If the user has not provided a full profile, read `references/student-profile-template.md` and use it to structure the missing information.
3. Read `references/writing-rules.md` before drafting.
4. Read `references/sample-email.md` only when you need a concrete example of tone, density, and fit mapping.
5. Use `scripts/check_outreach_draft.py` on a completed draft when you can write the draft to disk.

## Workflow

### 1. Build the student profile

- Extract school, major, year, GPA or rank, English level, research, quantified results, competitions, and tools.
- Prefer the newest explicit source.
- Distill the profile into 3-5 fit anchors that can recur across professors: problem domain, methods, hardware or data modality, quantified outcomes, and implementation or writing strengths.

### 2. Build the professor brief

- Collect the professor's name, email, institution, lab or group, research keywords, and any clear admissions signal.
- Prefer official homepages, lab pages, Google Scholar, Semantic Scholar, and other primary sources.
- Record exact paper titles, venue, year, and DOI or stable link when available.
- Never invent paper titles, DOI, authorship roles, or admissions signals.

### 3. Read the research line, not isolated papers

- Read enough representative papers to identify the professor's main thread, how it evolved, and what technical problem the lab cares about.
- Aim for 5-10 papers in the literature note and cite at least 3 specific papers in the final email unless the user explicitly wants a shorter first-touch note.
- Summarize the research line as a progression, not a bag of keywords.

### 4. Map fit before drafting

- Create 2-3 concrete fit bullets before writing full prose.
- Make each fit bullet contain what the student did, one quantified result or concrete technical contribution, and which professor paper, direction, or lab thread it maps to.
- Prefer methodological overlap over vague topic similarity.

### 5. Draft the outreach email

- Follow the structure, constraints, and banned phrases in `references/writing-rules.md`.
- Keep the tone respectful, direct, and specific.
- Replace empty praise with evidence from papers, methods, and problem framing.
- For batch work, finish one professor end-to-end before moving to the next.

### 6. Package the output

- When the task is end-to-end, produce two artifacts: a literature note for the professor and the final outreach email.
- Use concise names such as `导师文献_<教授>_<单位>.md` and `套磁信_<教授>_<单位>.md` unless the user already has a naming convention.
- Include a metadata header in the email file with recipient, subject, date, and status.

### 7. Validate before finalizing

- Run `python scripts/check_outreach_draft.py path/to/draft.md` when possible.
- If you cannot run the checker, manually apply the checklist in `references/writing-rules.md`.
- If the draft lacks enough paper evidence, do not pad it with generic compliments. Strengthen the literature note first.

## Resources

- `references/student-profile-template.md`
  Use as a schema for extracting or collecting the student's background.
- `references/writing-rules.md`
  Apply the hard constraints for structure, tone, file format, and self-check.
- `references/sample-email.md`
  Use only as a structural example. Never copy professor-specific claims or phrasing.
- `scripts/check_outreach_draft.py`
  Run a quick heuristic check on finished drafts to catch missing paper citations, weak quantification, banned phrases, or obvious length issues.
