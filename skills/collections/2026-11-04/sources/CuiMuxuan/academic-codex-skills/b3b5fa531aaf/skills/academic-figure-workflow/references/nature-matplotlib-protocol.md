# Publication Matplotlib Protocol

Use this reference for Nature-like, journal-ready, or multi-panel quantitative
figures. The protocol is implemented by the YAML-driven package CLI; it does
not accept the retired CSV/JSON panel-spec configuration.

## FigureSpec Architecture

Before plotting, record one non-redundant claim and data source for every panel:

| panel | claim anchor | data source | plot type | semantic colour role | uncertainty/annotation |
|---|---|---|---|---|---|
| a | C1 | file/columns | bar/line/scatter/etc. | control/treatment/model | CI, n, or none |

Put the resulting panel mappings under `panels` in the versioned YAML
`FigureSpec`; list CSV/TSV files under `sources` and keep the caption in
`figure.caption`.

## Execution Rules

1. Follow the [package build/review workflow](figure-package-workflow.md):
   build a draft, inspect it, record review metadata, then run publication QA.
2. Use the fixed physical profiles: 89 mm single column or 183 mm double
   column, with a maximum height of 170 mm unless a venue override is explicit.
3. Preserve editable vector text (`svg.fonttype=none`, PDF font embedding where
   supported), and export SVG, PDF, 450 dpi PNG, and 150 dpi final-size preview.
4. Use readable defaults (normally 7–8 pt or larger); apply Nature's 5–7 pt
   range only when the spec records an explicit venue override.
5. Resolve an installed CJK font for Chinese/bilingual labels and validate
   minus signs, Greek symbols, superscripts, and subscripts.
6. Use semantic colour roles, non-colour cues, restrained backgrounds, and a
   labelled colourbar for continuous encodings. Reject rainbow and
   red/green-only semantics.
7. Keep titles, captions, figure numbers, author names, explanatory prose, and
   implementation notes outside the image.

## Review Loop

Inspect the 150 dpi preview at final insertion size. Check panel alignment,
shared legends, label clipping/overlap, uncertainty meaning, grayscale
separation, editable SVG text, PDF fonts, and provenance. Treat every P0/P1
issue in `qa/qa.json` as unresolved until the YAML source is corrected and
rebuilt. If corrections repeatedly make no progress, change the layout/chart
strategy or report the blocker. Retain the true review count; a fourth or
later successful pass is valid.

## Output Packet

Report source data and hashes, the YAML spec, editable rebuild source, SVG/PDF,
450 dpi PNG, 150 dpi preview, physical size, palette roles, caption,
visual-review status, QA JSON/Markdown, and remaining issues.
