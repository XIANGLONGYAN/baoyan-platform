# Quality Rubric

Use this before finalizing any paper explainer.

The quality target is paper-complete understanding: a reader should be able to finish the Markdown and understand the paper's full first-pass content without opening the original PDF. A fluent summary is not sufficient.

## 1. Severity Levels

- `P0`: wrong paper selected, major fabrication, severe distortion, unsafe deletion of source files, or final Markdown unusable.
- `P1`: output reads like a summary instead of an `exhaustive_single_file` explainer; reader still needs the PDF to understand the paper's core content; important factual error; major section omitted; key claim contradicted; discussed visual/formula/algorithm missing nearby; GPT Image 2 redraw changes source structure; or dense evidence converted into an inaccurate generated image.
- `P2`: missing section-by-section coverage checklist; missing core concept/term tracking; missing classic original viewpoint or short quote explanation; meaningful terminology omission or mistranslation; important English term or uncommon English word left unexplained so the reader needs a dictionary; important limitation/future work missing; reader background badly overestimated; section only gives a conclusion without the paper's reasoning process; visual present but not explained; term explanation appears without the term appearing nearby; or GPT Image 2 redraw lacks source crop/spec/verification.
- `P3`: unclear phrasing, weak transition, overly compressed explanation, repeated template rhythm, minor crop quality issue, weak reader adaptation, a section would benefit from an example or counter-intuitive note, or an English term has only a literal translation without 本文语境.

Fix all P0-P2 findings. Fix P3 findings that affect readability or trust. If any reviewer says the document still feels like a summary, rewrite the affected sections; do not patch them with one or two sentences.

## 2. Mandatory Self-Checks

### Depth Gate

- Confirm the output explicitly uses `exhaustive_single_file` depth unless the user asked for a brief summary.
- Confirm the Markdown includes `论文完整覆盖承诺`.
- Confirm the reader can understand the paper's structure, argument, visuals, formulas, evidence, limitations, and future directions without opening the original PDF.
- Confirm no important section is compressed into a generic "this section discusses..." paragraph.
- Confirm representative methods, attacks, defenses, datasets, benchmarks, cases, and failure modes are explained rather than only named.

### Structure Fidelity

- Compare paper table of contents with Markdown headings and `逐节覆盖清单`.
- Confirm every numbered section and important subsection is covered.
- If sections are merged, confirm the coverage checklist states exactly where they are explained.
- Confirm the paper route is correct: survey/review, method, system, or empirical.
- Confirm the explainer preserves the paper's real argument rather than only a high-level vibe.

### Coverage

- Check all major sections, subsections, takeaways, limitations, future directions, datasets, benchmarks, evaluation claims, formulas, algorithms, figures, and tables.
- Confirm all named figures/tables/formulas/algorithms appear in the full inventory with route `redraw/source/transcribe/explain/skip-with-reason`.
- Confirm skipped items have defensible reasons.
- For surveys, confirm the organizing taxonomy/framework is complete and subcategories are explained with examples and implications.
- For method/system/empirical papers, confirm equations, algorithms, pipelines, experimental setup, metrics, baselines, ablations, and findings are explained enough to reconstruct the paper.

### Factual Grounding

- Every major claim must be grounded in the paper.
- Label your own inference as analysis.
- Do not overstate evidence, benchmark strength, defense effectiveness, or novelty.
- If the paper says something is open or unresolved, preserve that uncertainty.
- Preserve classic original viewpoints, key definitions, taxonomy names, formulas, takeaways, limitations, and future work; short quotes may be used, long passages must be paraphrased accurately.

### Terminology and Reader Fit

- Search for important English terms and abbreviations.
- Confirm `核心概念/术语追踪表` includes first-use locations and explanation status.
- Confirm each important term is explained at first nearby use using `English（中文直译；本文语境：...）` when the reader's English level is weak or unknown.
- Search for English vocabulary blockers such as `retrieval`, `malicious`, `hallucination`, `jailbreak`, `prompt injection`, `runtime monitor`, `benchmark`, `supply chain`, `spoofing`, `attestation`, `robustness`, and `alignment`; confirm they have 中文直译 and 本文语境 near first use.
- Confirm headings, figure/table inventories, and term tables do not leave important English phrases unexplained.
- Confirm long-distance reappearances include short Chinese reminders when needed.
- Confirm there is no detached explanation of a term that does not appear in the surrounding prose.
- Confirm explanations connect to the inferred reader's background and fill likely gaps.
- For hardware/CPS/sensor/industrial-control/security-certification/math/attack/evaluation/system terms, add background bridge + intuition + technical meaning + what breaks if ignored.

### Visual, Formula, and Algorithm Fidelity

- Search for `Fig.`, `Figure`, `Table`, `Equation`, `Eq.`, `formula`, `algorithm`, `图`, `表`, `公式`, `算法`.
- Confirm every discussed object appears nearby.
- Confirm every object is explained immediately after embedding.
- Confirm source screenshots are legible and cropped to the relevant object.
- Confirm formulas and symbols are not mistranscribed.
- Confirm formula explanations include symbols, intuition, and why the paper needs the formula.
- Confirm algorithm pseudocode preserves inputs, outputs, loops, conditions, and control flow.

### GPT Image 2 Redraw Fidelity

For each conceptual redraw:

- Assets include `figXX_source.png`, `figXX_redraw_zh.png`, and `figXX_redraw_spec.md`.
- `figXX_redraw_spec.md` lists all nodes, arrows/relations, groupings, hierarchy, legend/color meanings, key labels/numbers, and forbidden changes.
- The redraw was produced by Codex built-in GPT Image 2, not Mermaid/SVG/Markdown.
- The redraw preserves all source facts and does not add unsupported facts.
- Chinese text is readable.
- Tables, numeric plots, formulas, screenshots, and evidence examples were not sent through image generation.
- If GPT Image 2 failed twice, final Markdown embeds source crop and records the failure.

### Readability

- The document should read as a continuous explanation, not disconnected glossary blocks.
- Each major section should explain what it solves, the paper's reasoning process, key terms, visuals/evidence, why it matters, relation to neighboring sections, and a memory point.
- Hard concepts should include intuition, technical meaning, reader-background bridge, and failure consequence where useful.
- The reader should not need to open the original PDF to understand the discussed content.
- Long sections should be structured with subheadings and examples rather than compressed into dense paragraphs.

## 3. Required Multi-Subagent Review

If subagents are available and policy permits delegation, use at least three reviewers.

### Reviewer A: Coverage and Contradiction

Task:

- Compare PDF and Markdown.
- Verify every numbered section and important subsection is represented in the `逐节覆盖清单`.
- Find missing sections, omitted claims, missing limitations/future work, missing classic viewpoints, and contradictions.
- Verify every discussed figure/table/formula/algorithm appears nearby.
- Judge whether the document can replace a first full read of the original paper.

Output:

- Findings with severity P0-P3.
- Exact section or file references.
- A clear `summary-like? yes/no` judgment.
- A short list of "must fix before delivery".

### Reviewer B: Technical and Visual Fidelity

Task:

- Check terminology, taxonomy, formulas, algorithms, datasets, benchmarks, attacks, defenses, and figure/table interpretations.
- Check whether technical details are sufficient for the reader to reconstruct the paper's reasoning.
- Compare GPT Image 2 redraws against source crops and specs.
- Confirm non-conceptual evidence was not regenerated.

Output:

- Findings with severity P0-P3.
- Redraw pass/fail list.
- Terminology corrections.
- A list of technical sections that are too shallow, if any.

### Reviewer C: Reader Adaptation and Coherence

Task:

- Check whether the explainer is understandable for the inferred reader.
- Find terms explained away from context, missing background bridges, choppy transitions, or sections that feel like translation or summary without teaching.
- Identify places where intuition, concrete example, or "what breaks" explanation is needed.
- Judge whether a reader with the inferred background would still need the PDF to understand core content.

Output:

- Findings with severity P0-P3.
- Readability fixes.
- Reader-background gaps.
- A clear `still needs original PDF? yes/no` judgment.

Do not give reviewers your intended answers or suspected defects. Give them only the paper PDF, generated Markdown, assets directory, reader profile if available, and the review target.

## 4. Self-Check Fallback

If subagents cannot be used:

1. Compare table of contents with Markdown headings and `逐节覆盖清单`.
2. Search for all visual/formula references and verify nearby embedding.
3. Open every embedded asset.
4. Compare every GPT Image 2 redraw with its source and spec.
5. Re-read abstract, introduction, conclusion, and at least two middle technical sections.
6. Search for unexplained or misplaced terms.
7. Search for summary-like paragraphs that name categories but do not explain them.
8. Confirm classic original viewpoints and short quotes are preserved where useful.
9. Scan for choppy, template-like writing.
10. Verify naming, links, assets, and cleanup.

## 5. Repair Loop

After review:

- Patch Markdown, specs, or assets.
- If a section is too shallow, rewrite the section with full logic and evidence instead of adding a short note.
- Re-check affected sections and neighbors.
- Re-run link/asset scans.
- Mention verified items and residual risks in the final response.
