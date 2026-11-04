# FigureSpec Schema

Use a versioned YAML FigureSpec as the only configuration for the bundled
package generator. Local edits to existing figure sources do not require
migration to this schema.
Do not use the retired CSV/JSON panel-spec format. CSV and TSV remain valid data
sources when listed under `sources`.

Scientific labels may use Unicode scripts (`CO₂`, `10⁻³`), compact ASCII
scripts with one token or a braced group (`CO_2`, `H_{2}O`, `x^2`), or explicit
Matplotlib mathtext (`$x_i^2$`). Renderers preserve these as editable SVG
baseline-shift spans, Draw.io `<sub>/<sup>` HTML, or Matplotlib mathtext; do
not flatten formulas into images or rely on baseline characters alone.

```yaml
schema_version: "2"
profile: journal_double
backend: auto
figure:
  id: fig1_method
  kind: quantitative # quantitative | workflow | architecture | mechanism
  claim_anchor_id: C1
  caption: "Short external caption with claim anchor C1."
sources:
  - path: data/results.csv
    role: data
layout: {}
panels: []
visual_review:
  status: pending # approved after inspection is required for --publication
```

`auto` selects Matplotlib for `quantitative`, Draw.io for `workflow` and
`architecture`, and SVG for `mechanism`. Set a backend explicitly only when the
requested output is appropriate for the figure kind.

Profile meanings:

| profile | target |
|---|---|
| `screen_preview` | readable review preview |
| `journal_single` | 89 mm single column |
| `journal_double` | 183 mm double column |
| `thesis_zh` | Chinese thesis page width and CJK typography |

The build creates a manifest, source/provenance copy, editable source,
SVG/PDF/PNG exports, preview, QA JSON/Markdown, and sidecars. Captions and
long claims remain outside the image.

Schema v2 makes topology and visual review explicit for structural diagrams.
Workflow and architecture specs must provide `diagram.layout.topology` as one
of `linear`, `branch_join`, `swimlane`, `feedback_loop`, `hub_spoke`, or `dag`.
Nodes may declare `lane`, `rank`, `order`, `ports`, `min_size`, `emphasis`, and
semantic `shape` (`process`, `data`, `document`, `decision`, `note`, or
`container`); edges may declare `kind` (`success`, `failure`, `optional`,
`feedback`, `data`, `control`, `evidence`, or `annotation`), `source_port`,
`target_port`, `priority`, `route`, `waypoints`, `feedback`, and `condition`.
`diagram.layout.channel_gap_mm` controls the minimum spacing reserved for
parallel orthogonal channels. Coordinates are ignored unless
`diagram.layout.mode: manual` is explicit. The built-in deterministic layout
engine is the default; `layout.engine: graphviz` is optional and falls back
with a diagnostic when Graphviz is unavailable.

Structural diagrams use a deterministic `diagram.layout.grid_mm` (default
`5`) for node positions, node dimensions, lane bounds, port coordinates, and
route waypoints. Use `1` for a dense exceptional case; do not use fractional
grid values. Text baselines and font metrics may remain fractional because
they are typography measurements rather than figure geometry.

Architecture figures may additionally declare `diagram.architecture` with
ordered `stages` and nodes with `stage`, `module`, `operator`, `tensor_shape`
(`tensor` is an alias), and `repeat` metadata. The architecture backend keeps
stage columns aligned, preserves stable within-stage ordering, and renders
tensor/repeat annotations as editable text. Edge kinds `skip`, `residual`,
`attention`, and `tensor` are architecture semantics; skip/residual edges are
placed on dashed external channels so the main tensor path remains legible.
This is a clean-room implementation of the public two-level overview/module
detail workflow described by `academic-figures-drawer`; that repository has no
verifiable license and no source material is copied.
