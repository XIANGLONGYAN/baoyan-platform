# Figure Package Workflow

Use this reference for reproducible or submission packages, not as a
prerequisite for a standalone local edit. The generator accepts only a
versioned YAML [FigureSpec](figure-spec-schema.md); CSV/TSV remain data sources,
not panel-spec alternatives.

## Build And Review

Record the purpose, claim anchor, evidence/data sources, caption, target
language/venue/profile, physical size, and output requirements in the spec.
For complex claims or panel roles, use the [argument contract](figure-argument-contract.md).
If evidence is pending, keep claims qualified and the package a draft; do not
invent an evidence identifier as a substitute for actual support.

Build a draft package to inspect before requesting publication acceptance:

```text
python scripts/figure_package.py build --spec figure.yaml --output figure-package
```

Inspect its final-size preview and the relevant editable/vector exports. Record
the actual review in `figure_manifest.yaml` under `visual_review`, approving
only the artifact inspected. Structural diagrams require reviewer, positive
integer `passes`, evidence paths within the package, completed checks, and an
empty remaining-defects list. Source or export changes invalidate that review:
rebuild and inspect the changed result before renewing approval. Keep source
hashes and provenance intact; do not hand-edit them to conceal differences.

Then run the [package QA entry point](qa-and-visual-regression.md):

```text
python scripts/figure_package.py qa --manifest figure-package/figure_manifest.yaml --publication
```

The build stages are Designer (specification), Drawer (backend generation),
Reviewer (programmatic and rendered QA), and Corrector (source correction).
Continue until the requested checks pass or a concrete blocker prevents
progress. Repeated no-progress corrections call for a changed strategy or a
scope discussion; the number of completed review passes is not an acceptance
ceiling. Retain the true count across subsequent user-requested corrections.

Publication mode fails rather than claiming completion when editable sources,
required exports, font/glyph checks, physical sizing, visual-review approval,
or a required optional capability is absent. Draft mode records unresolved
issues in `qa/` without claiming the figure is publishable.

## Package Deliverables

Retain the copied YAML, data/provenance hashes, editable source, SVG/PDF exports
when applicable, submission PNG, final-size preview, caption, visual/layout
spec, asset ledger, defect log, manifest, and QA JSON/Markdown. Default package
raster outputs are 450 dpi and 150 dpi preview; apply higher or different
venue requirements where supported, otherwise report the capability gap.
Diagram packages keep uncompressed `.drawio` or editable-text `.svg` and their
sidecars. [Export standards](export-and-editability-standards.md) cover format,
font and resolution decisions; [publication standards](publication-visual-standards.md)
cover target styling. Do not load both for an unrelated local edit.

If a reviewer manually edits a generated Draw.io figure, preserve that baseline
and compare with `python scripts/drawio_feedback.py --canonical ... --edited ...`.
Promote reusable geometry corrections into the YAML/layout rules rather than
replacing the canonical source with an untracked screenshot.

Handoff includes source/export paths, physical size, font/DPI status, caption,
placement when relevant, evidence trace, visual-review status, QA result, and
unresolved issues. Preserve user edits unless a redraw is requested.

Quantitative packages also include `sources/rebuild.yaml`, a local
`sources/figure_workflow/` runtime, and an editable `<figure-id>.py` entry
point. Run that entry point to produce a sibling rebuilt package; it uses only
the packaged source data and leaves the original audit package unchanged.
