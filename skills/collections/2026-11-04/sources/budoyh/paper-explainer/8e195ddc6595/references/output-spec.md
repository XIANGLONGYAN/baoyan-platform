# Output Spec

Use this file when writing the final Chinese explainer Markdown.

Default depth mode: `exhaustive_single_file`. The output is a paper-complete deep-reading document, not a summary. The reader should not need to open the original PDF to complete first-pass study of the paper.

明确禁止：不能输出摘要式短文，不能仅列主线，不能压缩章节，不能用泛泛总结替代原论文的逐步论证、代表方法、分类、实验/证据、局限和开放问题。

## 1. File Naming and Assets

Write the Markdown next to the source PDF.

Default output file:

- `<PDF stem>_精读讲解.md`

Create an adjacent assets directory:

- `<PDF stem>_精读讲解_assets/`

Use relative paths from Markdown to assets.

Recommended asset names:

- `fig01_source.png`: original cropped figure for audit
- `fig01_redraw_zh.png`: GPT Image 2 Chinese redraw used in Markdown
- `fig01_redraw_spec.md`: source fact checklist and verification record
- `fig01_source_failed_redraw.png`: optional source image used when GPT Image 2 redraw fails verification
- `table01_<short-slug>.png`: screenshot table
- `eq01_<short-slug>.png`: formula screenshot
- `alg01_<short-slug>.png`: algorithm-box screenshot

Do not use Mermaid/SVG/Markdown files as replacement assets for conceptual figures when GPT Image 2 is available or has failed. If GPT Image 2 fails twice, embed the source crop.

## 2. Required Opening

Every explainer must start with:

1. paper title, authors, venue/source, year, and citation context
2. **核心贡献一句话**: one sentence containing what the paper does, by what organizing idea/method, and what problem it solves
3. **论文完整覆盖承诺**: state that this is an exhaustive single-file first-pass replacement, not a short summary
4. **读者画像与补课地图**: inferred strengths and weak spots from background materials, without exposing private contact details
5. **怎么读这份精读**: a practical reading order
6. **全论文路线图**: plain-language map of the paper's logic
7. **逐节覆盖清单**: every numbered section and important subsection, with destination headings in the explainer; merged items must state where they are covered
8. **图表、公式与算法全量清单**: every named figure/table/formula/algorithm and its handling route
9. **核心概念/术语追踪表**: important English terms, 中文直译, 本文语境, first-use location, explanation status, and repeat-reminder rule
10. **经典原文观点与短引清单**: classic definitions, thesis sentences, takeaways, or short quotes preserved from the paper, each with a nearby explanation
11. **读者可能卡住的背景补课地图**: concepts that may block understanding and where they are explained

## 3. Writing Rules

- Write in Simplified Chinese.
- Preserve important English terms.
- Explain terms only when the term appears in the nearby prose.
- First-use explanation format: `English term（中文直译；本文语境：...；和读者背景的连接 when useful）`.
- English vocabulary guardrail: assume the reader may not know academic English. Important technical terms and uncommon general words must not appear as bare English at first use.
- Use high-density first-use explanations when English level is weak or unknown. Cover technical terms and blocker words such as `retrieval`, `malicious`, `hallucination`, `jailbreak`, `prompt injection`, `runtime monitor`, `benchmark`, `supply chain`, `spoofing`, `attestation`, `robustness`, and `alignment`.
- Chapter headings, figure/table inventories, term tables, and body prose must all obey the vocabulary rule when the English phrase is needed for understanding.
- If an explained English term reappears much later or in a different major section, add a short reminder such as `retrieval（检索）` rather than repeating the full explanation.
- Do not create a detached glossary at the beginning unless the paper itself has a glossary.
- Prefer teaching prose over literal sentence-by-sentence translation.
- Preserve the paper's full structure, frameworks, taxonomies, figures, tables, formulas, algorithms, datasets, takeaways, limitations, and future directions.
- Use the paper's actual claims. If a statement is your inference, label it as analysis rather than paper claim.
- If the paper does not discuss something, say `论文中未明确说明` instead of filling the gap.
- Keep classic short quotes when they carry the paper's thesis; explain them immediately below.
- Do not include phone numbers, email addresses, WeChat IDs, or other contact details from resumes or paper author blocks unless the user specifically asks.
- Do not output a "作品简介" style document. If a section only names categories without explaining their logic, evidence, and implications, it is too shallow.
- Do not only list the main thread. Important subcategories, representative methods, examples, failure cases, datasets, benchmarks, limitations, and open questions must be expanded.

## 4. Completeness Standard

The explainer must be complete enough for a diligent reader to reconstruct the paper.

For every numbered section and important subsection, include:

- what question this section answers in the paper
- the original argument steps in order
- key definitions, assumptions, and terms introduced here
- all figures/tables/formulas/algorithms discussed or needed for understanding
- representative methods, examples, cases, datasets, attacks, defenses, evidence, or results
- limitations, caveats, failure modes, or open problems mentioned in this section
- relation to the paper's central thesis and neighboring sections

If a section is genuinely minor, it may be brief, but it still needs a coverage entry and a reason. Never silently omit a numbered section.

## 5. Self-Contained Visual and Formula Rule

If the prose discusses a figure, table, formula, equation, algorithm, result, benchmark, or evidence example, the object must appear nearby as:

- GPT Image 2 Chinese redraw, for verified conceptual figures
- source crop, for evidence examples, dense diagrams, failed redraws, plots, and screenshots
- Markdown table, for small tables that can be faithfully converted
- LaTeX block, for formulas that can be confidently transcribed
- pseudocode or screenshot, for algorithm boxes

Use "embed before explain":

1. Insert the figure/table/formula/algorithm.
2. Explain every important part inside it.
3. Explain what claim it supports.
4. Explain what the reader should remember.

## 6. Figure Handling Routes

Mark every figure, table, formula, and algorithm as one of:

- `redraw`: conceptual figure; must call Codex built-in GPT Image 2 first
- `source`: experimental plot, numeric chart, visual example, screenshot, dense diagram, evidence figure, or failed GPT Image 2 redraw
- `transcribe`: faithful Markdown/LaTeX/pseudocode transcription
- `explain`: object is simple enough to describe directly, with reason
- `skip-with-reason`: not discussed or not needed, with explicit reason

The inventory must include all named objects, not only objects mentioned in the final prose.

### GPT Image 2 Redraw Requirements

For every `redraw` figure:

1. Save `figXX_source.png`.
2. Write `figXX_redraw_spec.md` before generation.
3. Call Codex built-in GPT Image 2 through the image generation tool.
4. Save `figXX_redraw_zh.png`.
5. Verify against `figXX_source.png` and `figXX_redraw_spec.md`.
6. Embed only if no source facts are added, removed, reordered, or reinterpreted.

The redraw may simplify style and translate labels, but must preserve all factual structure. It must be readable Chinese, not pseudo-text.

### Forbidden Fallbacks

Do not replace a conceptual figure with Mermaid, SVG, Markdown diagram, ASCII art, or manually drawn chart when GPT Image 2 is required. If GPT Image 2 fails twice, embed the source crop and explain it in Chinese.

## 7. Section Writing Pattern

For each major section:

- **本节解决什么问题**: what the section contributes to the paper
- **原论文逐步怎么论证**: the paper's argument in order, not a compressed conclusion
- **关键概念/术语首次出现解释**: explain terms in context
- **英文词汇护栏**: preserve English terms but give 中文直译 and 本文语境 at first use; repeat short Chinese reminders when needed
- **图表/公式/算法/表格嵌入与逐项讲解**: embed before explain, and walk through important parts
- **代表方法/案例/证据完整展开**: do not only name methods, attacks, datasets, or examples
- **和你已有知识怎么连接**: reader-background bridge
- **常见误解与反直觉点**: when relevant
- **本节与前后文关系**: why this section is placed here
- **本节记忆点**: a short synthesis

For hard concepts, add:

- `先用直觉理解`
- `技术上它是什么意思`
- `和你已有知识怎么连接`
- `如果忽略它会出什么问题`

Use this especially for hardware, sensor, CPS, robot, industrial-control, security-certification, cryptography, formal-methods, mathematical, benchmark, and system-architecture topics when the reader profile suggests gaps.

## 8. Formula and Algorithm Handling

For important formulas:

- Transcribe in LaTeX when safe.
- Explain every symbol.
- Explain the formula in words.
- Explain the intuition and why the paper needs it.
- Explain what would be misunderstood if the formula were skipped.

For complex or risky formulas:

- Include a screenshot.
- Add a partial explanation only where confident.

For algorithms:

- Transcribe short pseudocode when safe.
- Screenshot dense algorithm boxes.
- Explain inputs, outputs, loops, conditions, control flow, and role in the paper.

If the paper has no important formulas or algorithms, state that in the inventory and conclusion.

## 9. Survey Template

For `survey/review` papers:

- Explain the survey scope and why the survey exists.
- State the organizing axis early: taxonomy, framework, threat model, benchmark map, or knowledge gaps.
- Preserve all major numbered sections and important subsections.
- Keep comparison with prior surveys if the paper makes it.
- For every taxonomy, explain why the categories are separated, what examples belong to each category, and what defense/evaluation implication follows.
- Do not reduce long taxonomy sections to a list of labels. Expand representative works, attack/defense classes, datasets, benchmarks, failure cases, and open problems.
- Include limitations and future directions with the paper's supporting reasoning.

Recommended section close:

```markdown
**本节记忆点。** ...
```

## 10. Method/System/Empirical Template

For non-survey papers, preserve the original order and ensure the reader can answer:

- What problem is solved?
- What is the input/output or system boundary?
- What is the method/system/data pipeline?
- What assumptions are made?
- What are the important equations, algorithms, components, or interfaces?
- What evidence supports the claim?
- What datasets, baselines, metrics, and ablations are used?
- What breaks, degrades, or fails?
- What limitations remain?

## 11. Final Close-Out in the Document

End the document with:

- the paper's real contribution
- what a beginner should remember
- limitations, caveats, and unresolved questions
- visual/formula embedding status
- self-check record, including GPT Image 2 usage and any failed redraws
- a short note that the document is a detailed explainer, while source-paper verification is still recommended for formal citation or reproduction
