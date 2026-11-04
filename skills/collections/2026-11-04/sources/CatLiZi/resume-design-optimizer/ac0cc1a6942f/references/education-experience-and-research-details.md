# Education, experience, and research detail selection

Read this reference when a resume has the right sections but the individual lines still feel vague, conversational, misattributed, or overloaded. The goal is not to force every bullet into one formula; it is to retain the details that prove fit and remove lines that merely narrate a process.

## Education: keep provenance visible

For each institution, keep its facts together:

- institution, degree, major, and dates;
- GPA and scale, when favorable, required, or useful;
- rank and denominator, only when the population and date are known;
- relevant coursework actually completed in that program;
- thesis, research direction, academic honor, or qualification only when useful to the target; and
- language or standardized-test evidence when required or materially useful.

Do not merge courses selected from different degrees into one school's line. If graduate and undergraduate courses are both useful, label them separately under their actual institutions, such as `Graduate coursework` and `Undergraduate coursework`.

Treat institution, course, grade, rank, and test provenance as one claim. A correct score attached to the wrong degree is still a factual error. When two records disagree on rank, do not choose the better number; reconcile the population and date or omit the rank.

### Repeated education rows and career-wide facts

When two or more education entries use the same semantic fields, make the visual structure repeat exactly. Align institution, separator, major, degree, and dates with a shared CSS Grid, table layout, or equivalent semantic column system. Do not imitate alignment with full-width spaces, repeated non-breaking spaces, or unrelated margins. Keep the source order natural for text extraction, and define an intentional wrap or stacked fallback for long institution or major names rather than shrinking or clipping them.

Visual proximity implies provenance. Do not place a career-wide fact inside or immediately under the final institution merely because there is available space. Language tests, work authorization, geographic availability, and voluntarily disclosed membership or affiliation status should use a distinct profile or qualification row after the complete education block, unless the fact was actually awarded by or applies only to one institution. Add enough local spacing to signal the boundary without creating a large empty band. Never infer or add sensitive affiliation information; include it only when the user explicitly supplies and authorizes it for the target context.

### Language evidence

Language ability can be a hard gate, a preferred qualification, or a minor supporting signal. Check the target before allocating space.

- Prefer a verified test and score over an unsupported phrase such as `good English`.
- A test score proves that test result; it does not automatically prove `fluent` or `working language` proficiency.
- When a verified result is modest but the field is still relevant, use one compact factual line instead of hiding it or overstating it.
- Add a separate proficiency label only when the user can defend it through actual reading, writing, speaking, or work evidence.

## Bullet utility gate

A strong compact bullet usually contains several of these elements:

`named object or problem -> personal action or decision -> mechanism -> scope or constraint -> validation or result`

Not every bullet needs all five. Each bullet should carry one main idea and, for a compact one-page resume, normally stay within one or two rendered lines. Three or four bullets are usually enough for one major experience when each has a distinct job.

### STAR-informed, not STAR-formatted

Use Situation, Task, Action, and Result to recover missing facts or prepare interview follow-up, not as four mandatory labels in the submitted resume. The title or context line can usually carry the situation and task; bullets should spend their limited space on the candidate's action or decision, the mechanism or constraint, and the validation or result.

An important entry needs observable proof, but not necessarily a number. A shipped artifact, accepted review, passed test suite, reproducible experiment, closed failure mode, documented research status, or other verifiable outcome can be stronger than an unsupported percentage. Do not force every experience into three to five bullets: give anchor stories the depth they earn, use one or two bullets for major supporting evidence, and compress minor supporting entries to one high-utility sentence when appropriate.

Keep details that answer:

- What product, system, workflow, dataset, or research problem was involved?
- What did the candidate personally implement, design, analyze, decide, or verify?
- How did it work, and which technical choice matters?
- What scale, constraint, boundary, or failure mode made the work non-trivial?
- How was completion or quality verified?
- What result, comparison, delivery state, or research status can be defended?

Delete or rewrite lines that only say the candidate:

- became familiar with a business or process;
- moved from one phase to another;
- learned, understood, touched, or gained exposure;
- participated without naming a contribution;
- clarified a boundary solely to explain how the resume was written; or
- improved quality, efficiency, or stability without an observable mechanism or result.

These facts may matter in an interview narrative, but they do not automatically deserve a resume line.

## Internship and work entries

For a technical internship, allocate bullets by evidence role rather than chronology:

1. **Product and delivery scope**: name the product or system, platform, user-facing or internal scope, and the candidate's delivery responsibility.
2. **Concrete implementation**: name the module, interface, workflow, data path, or technical mechanism the candidate implemented or changed.
3. **Engineering constraint**: show reliability, performance, permissions, state, compatibility, testing, observability, or another non-trivial constraint.
4. **Validation or result**: state shipped status, test evidence, review outcome, quality result, or a supported metric.

Do not spend a bullet explaining that the candidate first learned the business and then began higher-level work. Replace the transition with the artifact or mechanism produced in the later phase. Employer-specific project names should be followed by a generic descriptor so an external reader can understand their purpose.

Team context can appear once, but personal action comes first. A team result does not become personal causality merely because it appears in the candidate's bullet.

## Research entries

An industry-facing research entry should normally make the following legible:

1. **Research problem**: the failure mode, gap, or constraint being studied.
2. **Personal contribution**: the proposed method, system component, benchmark, experiment, or engineering contribution.
3. **Evaluation setting**: dataset, scenario count, sample size, protocol, baselines, or other comparison conditions.
4. **Observed result**: metric, baseline comparison, qualitative finding, or completed milestone.
5. **Status and boundary**: published, accepted, submitted, in preparation, ongoing, partial, internal, or not yet statistically validated.

Evaluation infrastructure deserves a bullet only when it demonstrates research rigor or target-relevant engineering, such as protocol alignment, failure-denominator preservation, checkpoint recovery, exact-set comparison, or reproducible audit. Do not let tooling displace the research question, method, and result.

For ongoing research, report what has already been observed and keep intended impact separate. Simplify domain jargon enough that a technical recruiter outside the subfield can still identify the problem, contribution, and evidence.

## Skills and parser considerations

A dedicated skills section is optional for human readers, but some recruiting parsers identify skills more reliably when important technologies appear in a compact labeled section. Decide from the target channel and page budget:

- keep a short skills line when required keywords would otherwise be absent or hard to locate;
- omit a repetitive skills block when the same capabilities are already easy to find in concrete entries and the page has stronger evidence to show;
- list technical, language, laboratory, or procedural skills, not unsupported soft-skill adjectives; and
- never use a skills section to upgrade exposure into implementation proficiency.

## Official guidance consulted

These rules synthesize and paraphrase official guidance rather than copying a single template:

- [MIT CAPD resume toolkit](https://capd.mit.edu/resources/career-toolkit-crafting-an-effective-resume/) emphasizes project, action, and result statements, relevant tasks, outcomes, and accessible research descriptions.
- [Yale OCS resume formatting](https://ocs.yale.edu/resources/resume-formatting/) recommends concise action-driven experience bullets, quantified results where possible, relevant coursework, and explicit language-skill levels.
- [Harvard MCS resume guide](https://careerservices.fas.harvard.edu/resources/create-a-strong-resume/) prioritizes specific, active, fact-based, skimmable language and demonstrated results.
- [Carnegie Mellon graduate engineering resume guide](https://www.cmu.edu/career/documents/sample-resumes-cover-letters/resume_guide_college_of_engineering_graduate_students_2023.pdf) recommends one key idea per bullet and an action, context, and result structure.
- [UC Berkeley research resume samples](https://www.career.berkeley.edu/prepare-for-success/resumes/sample-resumes/) emphasize the research role, the research itself, personal impact, and results.
- [Microsoft Careers parser guidance](https://careers.microsoft.com/v2/global/en/transparency.html) recommends descriptive titles, simple structure, job-nested projects, judicious acronyms, and a discoverable skills section.
