# Venue Intelligence

Fetch live guidelines before writing. Save to `writing_outputs/<project>/venue_profile.yaml`.

## Search queries (run in parallel)

```
"[journal name] author guidelines submission [current year]"
"[journal name] instructions for authors word limit"
"[journal name] generative AI authorship policy"
"[university name] 学位论文 撰写规范"
"[funder] proposal format page limit"
```

## URL patterns

| Publisher | Pattern |
|-----------|---------|
| Nature family | `nature.com/<code>/submission-guidelines` |
| Elsevier | `elsevier.com/journals/<journal>/guide-for-authors` |
| IEEE | `journals.ieeeauthorcenter.ieee.org` |
| ACM | `acm.org/publications/authors` |
| PLOS | `journals.plos.org/<journal>/s/submission-guidelines` |
| arXiv-only preprint | N/A — use field convention |

## venue_profile.yaml schema

```yaml
venue: ""
venue_type: journal | conference | thesis | grant
article_type: ""
guidelines_url: ""
fetched_date: ""

limits:
  main_text_words: ""
  abstract_words: ""
  abstract_structure: unstructured | structured | venue-specific
  abstract_sections: []
  references_max: ""
  figures_max: ""
  tables_max: ""

format:
  citation_style: ""
  reference_example: ""
  latex_template_url: ""
  class_file: ""

policies:
  ai_disclosure_required: true | false
  ai_disclosure_text: ""
  data_availability_required: true | false
  preregistration_mentioned: false

desk_rejection_signals: []
recent_editorial_priorities: []
```

## After fetch

- Citation style in profile **overrides** skill defaults
- Word budgets drive outline section lengths
- Copy AI disclosure verbatim if required
- If fetch fails, state assumptions explicitly and mark `[VENUE UNVERIFIED]`
