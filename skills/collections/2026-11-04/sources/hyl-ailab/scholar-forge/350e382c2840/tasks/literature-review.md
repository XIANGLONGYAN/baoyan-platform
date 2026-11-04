# Task: Literature Review

## Scope

Narrative review, scoping review, or systematic review (PRISMA). Load [reporting-guidelines.md](../references/reporting-guidelines.md) for PRISMA.

## Workflow

1. **Define scope** — research questions, inclusion/exclusion, time range, languages
2. **Search protocol** — databases, queries (reproducible strings), date run
3. **Screen & extract** — use extraction matrix below
4. **Synthesize** — thematic (not paper-by-paper laundry list)
5. **Gap analysis** — what is missing; justify your contribution

## Extraction matrix template

| ID | Authors | Year | Method | Data | Key finding | Limitation | Theme |
|----|---------|------|--------|------|-------------|------------|-------|
| 1 | | | | | | | |

## Structure

```
Abstract
Introduction (scope, RQs, why review now)
Methods (search, screening, quality appraisal) — required for systematic
Results (PRISMA flow + thematic synthesis tables)
Discussion (trends, contradictions, gaps)
Conclusion (actionable future directions)
References
```

## Synthesis rules

- Group by **theme** or **methodology**, not publication year alone
- Each paragraph: claim about the field + supporting citations + gap
- Quantitative review: report search counts, inclusion counts, quality scores

## Output

- `review.tex` + `references.bib`
- `search_log.md` (queries, dates, counts)
- `extraction_matrix.md` or `.csv`
- PRISMA flow diagram description (or TikZ if user requests)
