# Resume Design Profiles

Choose the output contract before editing content or CSS. Do not infer a universal resume format from the bundled gallery.

## Required design decisions

Record these fields for each deliverable:

| Field | Typical values | Rule |
|---|---|---|
| `locale` | `en-US`, `en-GB`, `zh-CN`, custom | Controls language, date style, field choices, and writing direction. |
| `page_size` | A4, Letter, official form | Follow the application requirement; otherwise use a locale-appropriate default and state it. |
| `page_limit` | 1, 2, unrestricted/academic | Never compress below legibility merely to satisfy an assumed limit. |
| `photo_policy` | required, allowed, discouraged, prohibited, unknown | Use a photo only when appropriate and authorized. Unknown does not mean required. |
| `density` | compact, balanced, spacious, official | Choose for the audience and amount of evidence, not to fill space artificially. |
| `layout` | single column, light sidebar, custom official | Prefer natural reading order; use sidebars knowingly. |
| `output` | HTML, DOCX, PDF, source plus PDF | Preserve an editable source whenever possible. |

The target employer, school, application portal, or supplied template is authoritative. If a convention is uncertain and materially affects the application, verify it or ask the user.

## Information priority

Section order is a screening decision, not a cosmetic afterthought. Record the ordering rationale whenever a resume is created or substantially redesigned.

### First-screen scan and impact strips

Before adjusting typography or spacing, run the five-second scan and optional impact-strip checks in [evidence-hierarchy-and-first-screen.md](evidence-hierarchy-and-first-screen.md). The strip must mirror the current anchor stories; recheck it after any project, metric, or section-order change even when the CSS is unchanged.

### Mainland China campus and early-career technical profiles

When education is an explicit eligibility gate or a strong positive signal, use:

`header -> education -> core internship / work -> core research or project -> skills -> selected honors / public work`

Place the education block immediately after the header or compact impact strip. Include the exact degree, major, dates, and only favorable, evidence-backed GPA/rank facts. This ordering applies to mainland China technology campus recruitment, domestic PhD applications, and other China-based early-career applications unless an official form specifies another order.

For experienced-hire or non-China profiles, let recent role-relevant impact lead when it is more useful than education. Do not apply the education-first rule mechanically outside its target context.

### Repeated-record alignment

Repeated rows should expose repeated structure. For education and other compact records, use one shared set of columns for corresponding fields such as institution, separator, major, degree, dates, role, or location. Measure the rendered x positions when alignment is a visible design requirement; do not rely on manually typed spaces. The visual grid must preserve logical source order and selectable text. If content length varies, use declared flexible columns and deliberate wrapping rather than independent offsets that drift between rows.

Career-wide qualifications must not look like facts earned at the nearest institution. Put language tests, work authorization, availability, location preference, and user-authorized affiliation or status in a separate profile/qualification row unless their provenance is institution-specific. Use grouping and spacing to make that semantic boundary visible.

## Density profiles

### `compact-a4`

Used by the five bundled master templates. It is intended for evidence-rich, one-page A4 resumes.

- measure the final populated resume after the latest edit, not only the master template;
- meaningful content bottom: 92%–97% of page height;
- below 92%: underfilled draft that must be improved or explicitly reclassified;
- below 85%: hard layout failure for this profile;
- no overflow in either axis;
- body text at least 9 pt;
- no irrelevant filler, fake footer, oversized decoration, or hidden text.

Resolve underfilling by selecting more relevant verified evidence, deepening thin bullets with supported technical or outcome detail, adding a target-useful evidence section, and then tuning spacing and hierarchy. If the fact base is genuinely too small, request more evidence or switch profiles with user approval. Do not manufacture content to satisfy the percentage.

### `custom-compact`

Use only when an official format or explicit user preference requires a denser or looser one-page derivative than `compact-a4`.

- record the accepted occupancy range and why it differs from the default;
- preserve a body-text floor of at least 9 pt unless an authoritative supplied format requires otherwise;
- require zero horizontal and vertical scroll overflow;
- preserve visible bottom clearance and readable local gaps even when global occupancy is high;
- measure the populated derivative after every wrapping, font, photo, or spacing change; and
- do not promote this contract into the bundled templates or unrelated resumes.

Use [iterative-content-and-layout-refinement.md](iterative-content-and-layout-refinement.md) to redistribute line budgets and whitespace before reducing type.

### `balanced`

Use for ordinary one- or two-page resumes where reading comfort matters more than maximum density.

- judge hierarchy, scanability, and section balance visually;
- avoid a nearly empty final page or stranded section heading;
- do not enforce the bundled 92%–97% threshold.

Balanced does not mean accidentally empty. Large unused regions should be a deliberate readability choice, not the result of forgetting to reflow content or remove an empty section.

### `spacious-academic`

Use when publication detail, research narrative, or senior experience legitimately needs more pages.

- prioritize complete citations, roles, dates, and research status;
- keep page breaks stable and avoid splitting short entries;
- do not add low-value content merely to fill the last page.
- avoid a mostly empty trailing page; consolidate or rebalance it unless complete citations or an official structure require otherwise.

### `official-form`

Use when an institution supplies a form or fixed field order.

- preserve required labels, order, page size, and signature/photo rules;
- treat the official format as the layout authority;
- maintain a separate evidence-grounded source if the form is hard to edit.

## Language and font validation

- Set the HTML `lang` attribute to the actual content language in the copied output.
- Select local or embedded fonts that cover every target writing system.
- Test real representative glyphs after export; a generic Latin-only check does not validate CJK, Arabic, Devanagari, or other scripts.
- Validate dates, capitalization, punctuation, name order, and section labels for the target locale.
- For right-to-left output, set direction explicitly and redesign the visual order instead of mirroring text fragments mechanically.

## Photo policy

The gallery includes a removable 25 × 33 mm placeholder to support photo-using contexts. It does not imply that a photo is expected everywhere.

- `required`: use the specified dimensions and image rules.
- `allowed`: include only when the user wants it and it supports the application convention.
- `discouraged` or `prohibited`: remove the slot and rebalance the header.
- `unknown`: leave the master placeholder during design comparison, then verify or remove it before delivery.

Before placing a real portrait, inspect its aspect ratio and usable crop. Do not stretch a square source into a portrait frame or vice versa. Choose left, right, or another target-appropriate placement from the actual header geometry and the user's preference, then reflow adjacent name, contact, positioning, and impact-strip content. A portrait is not successful if it leaves a wide dead zone below the header or pushes the rest of the page into an unstable density range.
