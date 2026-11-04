# Iterative content and layout refinement

Read this reference when a resume already has a viable structure but needs repeated one-page revisions, project selection, semantic title repair, density tuning, or line-by-line compression. The goal is to converge through controlled decisions instead of cycling through cosmetic rewrites.

## Start from a frozen baseline

Before a revision pass:

1. preserve the latest accepted editable source and export;
2. record the current target, page contract, density contract, photo policy, section order, and anchor stories;
3. measure page count, overflow, meaningful-content occupancy, and bottom clearance;
4. identify the exact content or gap being changed; and
5. create a new derivative version instead of silently rewriting an accepted one.

An old export is stale as soon as its source changes. Regenerate the PDF from the latest HTML even when the edit appears cosmetic, because a single character or label can change wrapping.

## Allocate space before writing

Treat page space as an evidence budget. Assign each entry a role before deciding how many lines it receives:

| Entry role | Typical treatment | Decision test |
|---|---|---|
| Hard gate | Exact, compact, early | Does it determine eligibility or first-pass screening? |
| Anchor story | Title, context line, and several distinct contribution bullets | Would this story materially explain why the candidate deserves an interview? |
| Major supporting project | Title, technical context, and one or two high-utility bullets | Does it add a target-relevant capability not already proved more strongly? |
| Compact supporting project | Title, personal boundary, short subtitle, and one dense sentence | Is its distinct signal worth the lines it consumes? |
| Archive | Keep in the fact workspace, omit from this version | Is it repetitive, generic, stale, weak, or hard to defend? |

These are heuristics, not mandatory counts. Do not give every project equal visual weight merely because every project is real. When several projects must coexist on one page, keep the anchor detailed and compress secondary entries asymmetrically.

## Use an outsider-readable semantic stack

Every important entry should be understandable without private organizational context:

1. **Title:** recognizable object, problem, or responsibility plus its purpose.
2. **Context or subtitle:** domain, platform, technical stack, scale, status, or personal boundary.
3. **Body:** action or decision, mechanism, constraint, validation, and result.

For project titles, prefer:

`project brand -> external function or problem`

Avoid titles that rely on:

- an unexplained internal codename;
- a raw metric with no task context;
- broad labels such as `AI`, `Agent`, or `Algorithm` without the served object;
- ambiguous implementation adjectives such as `local`, `recoverable`, `smart`, or `enterprise-grade` when the reader cannot tell what they modify; or
- technology names in place of a product or research object.

If an implementation property matters, expand it in the body. A title should first answer what the system does; a bullet can explain that it uses checkpoints, approval gates, rollback, or another mechanism.

## Make each line add a distinct signal

Use the following utility test before admitting or expanding a line:

`target relevance + evidence strength + new signal + interview defendability > line cost`

Common low-return lines include:

- a public link with no adoption, quality, or target value;
- a generic skills inventory already demonstrated by concrete work;
- a technology subtitle followed by a body that repeats the same technologies;
- chronological transition prose about first learning a business and later moving to another task;
- a second project that duplicates a stronger internship signal; and
- several metrics that all prove the same point.

When a supporting project remains useful but has low line budget, use a compact three-level pattern:

```text
Project or system title                         personal/team boundary
Short technical or domain subtitle
One sentence: action + mechanism + scale/result
```

Do not shrink the main body below the declared legibility floor merely to preserve a weak line.

## Contextualize metrics and statuses

Every visible number should answer enough of the following to be interpretable:

- what task, system, dataset, population, or process it measures;
- which metric or unit is used;
- the denominator, scope, or evaluation setting;
- the comparison baseline, when a delta is stated; and
- whether the value is final, partial, internal, user-confirmed, or externally published.

Do not average incomparable baselines merely to create a larger headline. Do not replace a named baseline with `SOTA` unless the evidence actually establishes the relevant state of the art under a comparable public protocol.

Treat status words as factual locks. `In preparation`, `submitting`, `submitted`, `under review`, `accepted`, and `published` are different states. A user correction creates a new dated evidence record or change-log entry; do not silently rewrite historical evidence that supported an older delivered version.

## Tune density in the right order

Resolve a one-page conflict in this order:

1. remove or archive duplicated and low-value content;
2. compress wording while preserving mechanism, scope, result, and personal boundary;
3. change entry depth, such as converting a secondary project to the compact pattern;
4. rebalance component gaps, subtitles, margins, and page padding;
5. adjust typography only after the content architecture is sound; and
6. never use hidden text, meaningless filler, or unreadable type.

Inspect local gaps, not only a global occupancy percentage. A page can be numerically dense while one pair of entries feels crowded and another region looks detached. Reallocate whitespace: reduce an oversized gap and move part of it to a cramped transition while keeping total density stable.

When repeated records are intended to align, compare the rendered positions of their corresponding semantic fields instead of judging from text length alone. When a global qualification line appears visually attached to the final education or experience entry, move it to a sibling block and establish a small deliberate boundary before tuning global page density.

The bundled `compact-a4` default remains 92%–97%. An official requirement or explicit user preference may define a different custom density range. Record the custom range and rationale, keep body text at least 9 pt unless another format is authoritative, require zero scroll overflow, and preserve visible bottom clearance. Never turn one user's high-density preference into the universal default.

Measure the populated HTML with:

```bash
npm run measure:resume -- path/to/resume.html \
  --expected-pages 1 \
  --min-occupancy 92 \
  --max-occupancy 97
```

Pass a user-approved custom range when appropriate. Occupancy is a regression signal, not a quality score.

## Run a controlled micro-revision loop

For each requested change:

1. classify it as factual, semantic, structural, or cosmetic;
2. update the evidence ledger and claim map first when a fact, number, status, or ownership boundary changes;
3. make the smallest coherent source change in a new version;
4. compare the source delta with the accepted version;
5. remeasure HTML geometry and wrapping;
6. regenerate the export from that exact source;
7. inspect every rendered page and extracted fields; and
8. stop when the requested issue is resolved without creating a new hierarchy, evidence, or layout defect.

Do not describe a micro-edit as a complete packaging cycle. Conversely, after enough micro-edits change the hierarchy, anchor stories, or target fit, rerun the complete six-pass packaging cycle instead of continuing local patches indefinitely.

## Final convergence check

Before calling a one-page version stable, ask:

- Can a recruiter understand every title without knowing internal names?
- Are the strongest one to three stories still visually dominant?
- Does every supporting entry add a different useful signal?
- Does each material number and status retain its evidence boundary?
- Are title, subtitle, and body doing different jobs rather than repeating one another?
- Are pairwise gaps intentional and is the bottom clearance visible?
- Do repeated education or experience rows align by semantic field without manual spacing?
- Are career-wide facts visually separate from the institution or employer nearest to them?
- Does the HTML have zero horizontal and vertical scroll overflow?
- Was the PDF generated after the latest source change?
- Can every strong claim survive an interview follow-up?

If another revision would only exchange synonyms or redistribute imperceptible fractions of whitespace, stop and ask the user to review the current artifact.
