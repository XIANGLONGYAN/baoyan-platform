# Package QA And Visual Regression

Use this reference for package acceptance, not for an isolated source edit.
The package contract has one reviewer entry point (the second command is an
alternative wrapper, not an additional required test run):

```text
python scripts/figure_package.py qa --manifest figure-package/figure_manifest.yaml --publication
python scripts/figure_package_check.py --manifest figure-package/figure_manifest.yaml --publication
```

Both commands read the manifest and the packaged `sources/figure.yaml`; they
never infer a new figure specification from an export filename.  Reports are
written to `qa/qa.json` and `qa/qa.md`.

## Severity

- `P0`: malformed manifest, path escape, unreadable SVG/PNG, or another
  integrity failure.
- `P1`: a publication blocker, including missing editable/export files,
  incorrect physical size or DPI, unverifiable PDF fonts, missing CJK font
  evidence, clipped/overlapping SVG text, missing continuous colorbar,
  caption/title text on the canvas, colour-only red/green semantics, or an
  unapproved visual review.
- `P2`: a draft warning.  Review it before calling a package complete; draft
  mode reports it but exits successfully.

Publication mode returns non-zero for P0/P1.  A draft build may keep those
issues in the report while continuing the correction loop; it is never labelled
publishable solely because the command exits successfully.

## Deterministic Checks

The checker validates package paths, editable-source and export presence,
SVG XML/text nodes, text clipping/overlap estimates, PNG `IHDR`/`pHYs` size and
DPI, final physical dimensions, PDF font evidence (via `pypdf` when present),
CJK replacement/tofu markers and font metadata, heatmap colorbar labels,
external caption/title placement, and red/green non-colour cues.  It uses the
backend metadata contract (`physical_size_mm`, `dpi`, `font`, and
`panel_types`) rather than hard-coded filenames for the numerical checks.

The checker has no renderer dependency.  Missing optional capabilities are
reported as capability issues; publication mode fails closed rather than
silently treating an unverified artifact as ready.

## Flowchart-Specific QA

For `workflow` and `architecture` packages, the checker also validates the
frozen topology geometry in the SVG and editable Draw.io source. P1 findings
include missing route polylines or `mxGeometry` points, non-orthogonal Draw.io
edges, absent entry/exit port fractions, edge-edge crossings, edge-node or
lane penetration, edge-label collisions, short arrow terminal runs, and
non-feedback reverse-flow edges. Approved visual review metadata must identify
the reviewer, a positive integer count of completed passes (not a boolean),
final-size preview evidence, completed checks, and an empty remaining-defects
list. There is no maximum pass count: more corrections do not invalidate a
sound result. Never reset the count to make a package pass.

## Regression Helpers

`figure_workflow.qa.svg_object_statistics()` returns stable element, text, colour,
and viewBox counts.  Compare two results with
`compare_svg_object_statistics()` and explicit per-field tolerances.  For
raster previews, `tolerant_image_comparison()` reports changed-pixel fraction
and mean difference; it deliberately does not compare a whole-image hash.

Visual regression remains a reviewer aid, not a substitute for inspecting the
150 DPI final-size preview.  After correcting a defect, rebuild the package and
rerun both the deterministic checks and the rendered visual review.

For the visual inspection itself use [rendered figure QA](rendered-figure-qa.md).
Consult [export standards](export-and-editability-standards.md) for format/font
issues, [accessibility standards](accessibility-and-color-standards.md) for
encoding issues, and [publication standards](publication-visual-standards.md)
when target styling is in question. These are diagnostic branches, not a
mandatory reading stack for every review.
