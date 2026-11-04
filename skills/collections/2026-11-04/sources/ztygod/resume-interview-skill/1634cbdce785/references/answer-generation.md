# Reference answer generation

Use this reference whenever the user requests answers, scripts, or talking points for generated
interview questions.

## Default answer

Write a concise first-person reference answer that can be spoken in roughly 60–90 seconds:

1. Give the project context and goal.
2. State the candidate's contribution only when supported.
3. Explain the implementation mechanism with enough technical depth.
4. Explain a trade-off or limitation.
5. State results only when supported.
6. End with a realistic improvement or lesson.

Use natural spoken language rather than documentation prose. Do not overload the answer with
every visible technology.

Render the full question and answer with [answer-format.md](answer-format.md). Treat sections one
through three as preparation notes, not three additional full answers. Put the only complete
spoken response in section four.

## Evidence discipline

- Build the core answer from `verified` facts.
- Use `inferred` details only when the inference is strong and identify it in the evidence notes.
- Put unsupported but necessary details in `missing_details`.
- Never turn a repository feature into a personal ownership claim without candidate evidence.
- Never invent precise numbers. Prefer `[补充真实指标]` or the user's language equivalent.

## Rehearsal details

Only use `rehearsal` details when the user explicitly permits fictionalization, packaging, or
reasonable supplementation.

Keep rehearsal details:

- limited to low-risk context, collaboration process, decision rationale, minor obstacles, or
  lessons that are consistent with verified project evidence;
- minimal enough that removing them does not change the project's core technical truth;
- internally consistent with the repository, resume, job level, and other answers;
- explicitly listed under `rehearsal_details`.

Do not fabricate:

- employer, title, dates, customers, confidential data, production scale, revenue, or compliance;
- outages, security incidents, awards, patents, publications, or third-party endorsements;
- exact performance, conversion, cost, availability, or user metrics;
- implementation ownership that contradicts available evidence.

When the user permits fictionalization only for internships, apply rehearsal details only to
experience explicitly identified as an internship. Keep personal projects and full-time roles
evidence-grounded unless separately authorized.

## Answer quality check

Before returning an answer, verify that:

- every factual sentence maps to an evidence level;
- the answer directly answers the question;
- personal contribution is separated from team output;
- likely follow-ups will not immediately contradict the answer;
- missing metrics or decisions remain visible rather than silently filled.
- the same mechanism is not explained in detail in multiple sections.
