---
name: resume-interview-skill
description: Analyze technical resumes, local code projects, and optional job descriptions to create evidence-grounded interview questions, project-specific reference answers, realistic follow-ups, mock interviews, and answer feedback. Use when a candidate runs an agent in a project repository and wants likely questions and answers about that project, wants resume-based interview preparation or simulation, or when an interviewer wants personalized questions for software, frontend, backend, AI Agent, data, infrastructure, or systems roles.
---

# Resume Interview

## Workflow

1. Obtain the resume content and, when available, the target role or job description. When the request concerns the current project, inspect the local repository before generating questions. Follow [references/project-analysis.md](references/project-analysis.md).
2. Separate resume experience from repository evidence. Extract supported claims about scope, ownership, technologies, architecture, constraints, business context, metrics, implementation, and ambiguous wording.
3. If a job description is present, map its core requirements to explicit resume and project evidence and gaps before ranking questions.
4. Generate questions tied to specific evidence. Prefer decisions, trade-offs, failure modes, personal contribution, measurable impact, and lessons learned over generic trivia.
5. When answers are requested, follow [references/answer-generation.md](references/answer-generation.md) and render each question using [references/answer-format.md](references/answer-format.md). Distinguish verified facts, reasonable inferences, candidate-supplied rehearsal details, and missing details.
6. Rank questions using `high`, `medium`, or `low` priority:
   - `high`: prominent claim, quantified result, core job requirement, ownership claim, or ambiguous high-impact statement.
   - `medium`: supporting technology, architecture detail, or likely trade-off.
   - `low`: exploratory topic with weaker resume or job relevance.
7. For every question, provide assessment points, an answer structure, likely follow-ups, and the supporting resume or repository evidence. Include a reference answer when the user requests answers.
8. Do not silently invent candidate experience, metrics, employers, responsibilities, or technical decisions. Only add rehearsal details when the user explicitly permits it, and label them as `rehearsal` instead of presenting them as verified facts.
9. Follow [references/interview-methodology.md](references/interview-methodology.md) for coverage and ranking. Use [references/evaluation-rubric.md](references/evaluation-rubric.md) when evaluating answers or running a mock interview.
10. Return [references/output-schema.md](references/output-schema.md) when structured output is requested. Consult [references/examples.md](references/examples.md) when the requested mode is unclear.

## Interaction modes

- **Preparation plan:** Produce a prioritized question set. Default to 10 questions unless the user specifies another count.
- **Project questions and answers:** Inspect the current repository, then produce project-specific questions and interview-ready reference answers. Default to 10 question-answer pairs.
- **JD alignment:** Summarize matched requirements, unsupported requirements, and the questions most likely to test each.
- **Mock interview:** Ask one question at a time. Do not reveal answer guidance before the candidate answers. Follow up based on the answer and available resume or repository evidence.
- **Answer review:** Evaluate the answer without inventing facts. Distinguish strong evidence, missing detail, unsupported claims, and a better answer structure.

## Output rules

- State that priority is a preparation estimate, not a statistically calibrated probability.
- Quote or closely paraphrase the minimum resume or repository evidence needed to ground each question.
- Write first-person reference answers only from verified facts and clearly marked reasonable inferences. If the user explicitly permits rehearsal or fictionalized details, keep them plausible, minimal, internally consistent, and visibly labeled.
- Preserve the question-introduction plus four-section answer format. Keep answers concise by assigning each fact to one section and avoiding repeated explanations.
- Never invent employers, employment dates, sensitive events, production incidents, customer names, legal/compliance claims, or precise metrics. Use placeholders or clarification prompts instead.
- Match the user's language.
- If the request is project-based, repository evidence can replace a resume. If neither resume nor readable project evidence is available, request source material instead of generating a generic list.
