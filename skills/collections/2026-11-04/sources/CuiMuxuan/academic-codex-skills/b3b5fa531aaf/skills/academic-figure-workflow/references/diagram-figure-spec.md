# Diagram FigureSpec

Use this diagram section with the common FigureSpec.  Keep the external
caption in `figure.caption`; node and edge labels should only identify visual
objects and relationships.

```yaml
schema_version: "2"
profile: journal_double
backend: drawio # drawio for workflow/architecture; svg for mechanism
figure:
  id: fig_method_workflow
  kind: workflow
  claim_anchor_id: C1
  caption: "External caption for claim anchor C1."
diagram:
  page_name: Method workflow
  style: editorial # editorial | monochrome | classic; default is editorial
  node_budget: 12
  layout:
    topology: linear # linear | branch_join | swimlane | feedback_loop | hub_spoke | dag
    direction: horizontal
    mode: auto
    engine: builtin
    node_gap_mm: 8
    rank_gap_mm: 12
    channel_gap_mm: 6
    padding_mm: 8
  groups:
    - id: analysis
      label: Analysis
      role: core
  nodes:
    - id: cohort
      label: Source cohort
      role: external
      lane: analysis
      rank: 0
    - id: features
      label: Feature matrix
      role: data
      lane: analysis
      rank: 1
    - id: model
      label: Trained model
      role: model
      lane: analysis
      rank: 2
  edges:
    - source: cohort
      target: features
      label: extract
      kind: data
      source_port: right
      target_port: left
    - source: features
      target: model
      label: train
visual_review:
  status: approved
  reviewer: "reviewer-id"
  passes: 2
  evidence: ["exports/fig_method_workflow-preview.png"]
  checks: ["hierarchy", "alignment", "route clearance", "grayscale"]
  remaining_defects: []
```

`role` accepts `external`, `core`, `data`, `model`, `interface`, `risk`, and
`note`. The aliases `process`, `module`, `database`, `document`, `decision`,
and `actor` map to those roles. `shape` can explicitly select `process`,
`data`, `document`, `decision`, `note`, or `container`.

`diagram.style: editorial` is the default publication treatment. It uses a
restrained semantic palette, white/quiet fills, stronger node hierarchy, and
the same tokens in SVG, the 150 dpi preview, and Draw.io XML. Use
`emphasis: primary` for one dominant method/service node and
`emphasis: terminal` for an input or output artifact. `padding_mm` is an
optional bounded inset for dense diagrams that must fit a fixed journal box;
it does not change the final physical size.

## Flowchart topology rules

`topology` is an executable layout contract, not a visual hint:

- `linear` keeps one primary route and uses the declared reading direction.
- `branch_join` reserves separate rank-gap channels for each branch and merge
  edge; do not simulate a join by placing several edges on one midpoint.
- `hub_spoke` identifies the connected centre (prefer `emphasis: primary`) and
  distributes fan-in/fan-out terminals on the primary-facing sides. In a
  vertical figure, upstream edges leave through `bottom` and enter the hub at
  `top`; in a horizontal figure, use `right`/`left`.
- `swimlane` creates real lane containers. Nodes are children of lanes and
  cross-lane edges remain on the root layer so Draw.io cannot clip them.
- `feedback_loop` routes feedback edges through an external channel outside
  the node field; it must not run backward through the primary ranks.
- `dag` is the general layered fallback. Use it only when a more specific
  topology does not describe the semantic reading order.

The builtin engine enlarges rank gaps from actual fan-in/fan-out counts and
allocates deterministic orthogonal channels. Centre-aligned source/target
ports are assigned the middle (0.5) fraction and use a direct vertical or
horizontal route when no obstacle intervenes. Branch and join edges share a
single bend column/row when their terminal projections are disjoint; dense
hub groups are split into separate channels if sharing would overlap terminal
segments. `channel_gap_mm` controls the minimum separation between parallel
channels; it is not a substitute for a larger `node_gap_mm`. Explicit
`source_port`/`target_port` values override inference and should be used for
asymmetric or cross-lane connections. The same explicit side at both ends
(for example, `left` to `left`) declares an external-side route and preserves
both side midpoints rather than cutting through the primary flow field. A
source with three or more independent outputs must retain visibly separate
terminal runs; a shared visible trunk requires an explicit junction node.
For a vertical `hub_spoke` fan-out, the builtin router uses symmetric paired
elbow rows (outer spokes share one row, inner spokes share the next) while
keeping each horizontal terminal run independent. This is not a hidden trunk:
there is no shared segment unless the FigureSpec declares a junction node.
In a vertical workflow, an explicit mixed-side pair such as `right -> top`
routes laterally to an outside corridor before descending, so a same-column
audit or review node is never crossed. Use this when a cross-lane edge should
enter the destination from above but must leave the source from its side.

For evidence or conceptual boundaries, set `shape: container` and use an
`evidence` or `annotation` edge kind. A label containing “evidence boundary”
is recognised as a conservative fallback, but explicit semantics are
preferred. Containers are rendered with a dashed semantic boundary in SVG,
Matplotlib and Draw.io and are not treated as ordinary process steps.

Do not use a long explanatory sentence as a node or edge label. Put the claim
in the external caption and keep the canvas labels to object names and short
relationships. A dense fan-in, a route with less than 2 mm clearance, a
shared target port with insufficient terminal separation, or an arrowhead
without a straight terminal run is a publication defect.

Use automatic layout by omitting `x` and `y`. For a deliberate manual layout,
set `diagram.layout.mode: manual` and give every node `x`, `y`, `width_mm`, and
`height_mm`; coordinates are in millimetres. Do not mix automatic and manual
positions. The layout freezes one shared set of node boxes, ports, bends, and
label anchors for SVG, Matplotlib preview, and Draw.io XML.

The builder writes `visual-spec.md`, `layout-grid.md`, `asset-ledger.yaml`, and
`defect-log.md` beside the figure manifest. Draw.io edges use
`orthogonalEdgeStyle` with explicit ports and `mxGeometry` waypoints. Static
QA checks crossings, node penetration, port crowding, label collisions,
feedback corridors, reverse-flow edges, lane violations, orphan nodes,
text overflow, minimum font size, and non-colour semantic cues. A visual
review records the reviewer, the actual positive integer count of completed
passes, final-size preview evidence, completed checks, and remaining defects.
Pass count has no upper acceptance limit; approval depends on evidence and
resolved defects. See [package QA](qa-and-visual-regression.md).
### Structural geometry grid

Workflow and architecture diagrams default to a `5 mm` geometry grid. The
layout engine snaps node frames, lane bounds, ports, elbows, and waypoints to
that grid before renderers consume the shared geometry. Set
`diagram.layout.grid_mm: 1` only when a dense publication layout cannot fit on
5 mm increments. Text glyph metrics are exempt from this rule.

Millimetres are the canonical units recorded in `layout-grid.md` and shared by
the SVG/PDF preview. Draw.io's native canvas uses CSS pixels, so its editable
XML serializes the same structural coordinates as deterministic integer pixel
values and records `data-coordinate-unit="px"` plus the source grid metadata on
`mxGraphModel`. This avoids fractional hand-edit coordinates without changing
the publication-size contract.

### Scientific text and formulas

Node, edge, lane, axis, tick, legend, and annotation text supports Unicode
subscripts/superscripts (`CO₂`, `10⁻³`) and the compact ASCII form `_`/`^` with
one token or a braced group (`CO_2`, `H_{2}O`, `x^2`). Matplotlib labels may use
an explicit mathtext span such as `$x_i^2$`. Draw.io and SVG preserve the same
meaning as editable `<sub>`/`<sup>` or SVG baseline-shift spans; TeX is not
silently emitted into Draw.io, which does not evaluate LaTeX. Use braces for
multi-character scripts and keep formulas concise enough to fit the node.
