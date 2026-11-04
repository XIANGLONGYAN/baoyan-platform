# Template Catalog

Read this file during Stage 11 and before HTML generation. All choices are A4-printable, system-font based, selectable-text layouts. A template changes presentation, never facts.

## Selection Matrix

| Template | Layout character | Best for | Density | ATS |
| --- | --- | --- | --- | --- |
| `classic` | Formal single column with ruled sections | Finance, legal, government, general corporate | standard, dense | strongest |
| `modern` | Balanced 28/72 sidebar grid | Product, operations, technology, general use | standard | strong |
| `elegant` | Refined 30/70 grid with softer hierarchy | Consulting, education, marketing, design-adjacent | sparse, standard | strong |
| `minimal` | Airy single column with compact fact strip | Students, career starters, limited experience | sparse | strongest |
| `executive` | Strong leadership header and impact-first body | Managers, directors, senior commercial roles | standard, dense | strong |
| `technical` | Narrow skills rail and dense evidence column | Engineering, data, security, research engineering | standard, dense | strong |
| `academic` | Publication-friendly single column | Research, higher education, grants, laboratories | standard, dense | strongest |
| `compact` | Space-efficient single column | Long histories constrained to one page | dense | strongest |
| `timeline` | Chronology-forward body with restrained guide line | Multi-role professionals and career progression | standard | medium-strong |
| `editorial` | Asymmetric but ordered headline and section treatment | Consulting, strategy, content, brand, creative operations | sparse, standard | medium-strong |

## Recommendation Rules

- `sparse`: recommend `minimal`, `elegant`, and `editorial`; include `classic` when ATS conservatism matters.
- `standard`: recommend by role; default to `modern` when no stronger fit exists.
- `dense`: recommend `compact`, `classic`, `technical`, or `executive` before shrinking text.
- Academic or publication-heavy applications: recommend `academic` regardless of density.
- Photo requested: prefer `modern`, `elegant`, `technical`, `timeline`, or `editorial`.
- ATS-first or unknown employer system: prefer `classic`, `minimal`, `academic`, or `compact`.

Present only 2-3 recommendations with one-line reasons, plus `查看全部 10 种`. If the user does not care, choose the first recommendation and record the decision.

## Asset Paths

Each template lives at `assets/templates/<name>/template.html`.

## Shared Placeholder Contract

Every template accepts:

- `{{language}}`
- `{{profile.name}}`, `{{profile.headline}}`, and optional `{{profile.photo}}`
- `{{{contact_line}}}`, `{{{education_summary}}}`, `{{{skills_tags}}}`, `{{{languages_certs}}}`
- `{{{sections}}}` for semantic section markup
- `{{colors.primary}}`, `{{colors.accent}}`, `{{colors.background}}`, and optional `{{colors.panel}}`
- `{{fontBody}}`, `{{fontH1}}`, `{{fontHeadline}}`, `{{fontH3}}`, `{{fontLi}}`, `{{fontLeftH2}}`, and `{{fontLeftBody}}`
- `{{contentDensity}}`: `sparse`, `standard`, or `dense`
- localized labels: `{{labels.contact}}`, `{{labels.education}}`, `{{labels.skills}}`, and `{{labels.languages_certs}}`

Render triple-brace fields as trusted HTML generated from confirmed resume data. Escape all user-provided plain text before inserting it into HTML.

## Section Markup Contract

Generate `sections` with semantic `<section>`, heading, item, date, and list elements. Include these common classes so every template can style the same content:

```html
<section>
  <h2 class="section-title">项目经历</h2>
  <article class="item">
    <div class="item-header">
      <h3 class="ih">项目名称</h3>
      <time class="ih-date">2025.03 - 2025.06</time>
    </div>
    <div class="item-sub">角色 · 技术栈</div>
    <ul><li>经过确认的成果描述</li></ul>
  </article>
</section>
```

Do not convert headings or body text into images. Keep DOM order equal to the intended reading order.
