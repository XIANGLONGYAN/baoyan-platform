# Flowchart Engine Comparison and Local Adoption

This record documents the clean-room design basis for the local flowchart
engine. It is an implementation guide, not a copy of upstream code, XML,
templates, fixtures, images, or data.

| Project | Reviewed revision | Licence | Useful flowchart idea | Local adoption |
|---|---|---|---|---|
| [jgraph/drawio-mcp](https://github.com/jgraph/drawio-mcp) | `14b318b19cc37b159f841227b9d11fbd18ce18ea` | Apache-2.0 | Separate layered placement from libavoid-style obstacle-aware orthogonal routing; spread parallel edges; keep cross-container edges on the root layer. | Builtin deterministic layout first, shared orthogonal route geometry, real swimlane parent/child semantics, explicit route points in XML. The optional Graphviz adapter remains detectable. |
| [Agents365-ai/drawio-skill](https://github.com/Agents365-ai/drawio-skill) | `2ee141e0ff183ce76dc405370aeb142c6961aa45` | MIT | Treat autolayout, edge ports and diagram type as explicit authoring choices. | Reading direction is now a hard port constraint; topology is selected before layout; bilingual and semantic-shape cases stay in fixtures. |
| [Sunwood-ai-labs/draw-io-skill](https://github.com/Sunwood-ai-labs/draw-io-skill) | `131921b2039b02fc8ee16b23bdb951b1fbb59594` | MIT | Export lint catches edge-terminal, edge-label, label-rectangle, text-fit, contrast and emphasis defects, with dedicated negative fixtures. | Added final-run, label breathing-room, parallel-route and port-spacing checks; QA blocks only when the measured geometry is actually crowded. |
| [wentong2022-arch/flowforge-skill](https://github.com/wentong2022-arch/flowforge-skill) | `7a210ccb6f3724f91e15d614726de0be25f9e1a6` | MIT | Explicit archetypes for flow, loop, tree, hub, swimlane and decision diagrams; formulas use global gap constants and restrained themes. | `linear`, `branch_join`, `feedback_loop`, `hub_spoke` and `swimlane` are executable topology contracts, with dynamic rank gaps and a channel registry. |
| [bahayonghang/drawio-skills](https://github.com/bahayonghang/drawio-skills) | `27dac02ce3b4901c844aaa623ad64c3d577c3a72` | MIT | YAML-first academic overlay, themes, node budgets and submission gates. | YAML remains the sole FigureSpec; topology, channel spacing, asset ledger and visual review are recorded in sidecars. |
| [QIANJINYDX/research-drawio-skill](https://github.com/QIANJINYDX/research-drawio-skill) | reviewed reference only | no verifiable licence | Reference-image reconstruction and screenshot correction loop. | Process only: inspect the 150 dpi preview, make local corrections, rebuild and review while progress is possible. Change strategy when corrections stall; no fixed pass-count acceptance cap. No upstream assets or code are included. |
| [M1n-n9/academic-figures-drawer](https://github.com/M1n-n9/academic-figures-drawer) | `b2661ea9092f833dce93fb84ddbc2a90027eb610` | no verifiable licence | Semantic graph first; separate framework overview from module detail; preserve tensor shapes, repeated blocks, attention direction and feature interactions in editable Draw.io. | Clean-room architecture policy: explicit stages/views, stable stage alignment, editable title/module/tensor/×N hierarchy, external residual/skip channels, architecture-specific failure gates. No upstream code, prompts, templates, images or data are copied. |

## Root cause of the previous failures

The former implementation declared topology names but routed every topology
through one rank-packed grid. A rank gap was fixed before edge multiplicity
was known, all edges in a gap used the same midpoint corridor, and ports were
ordered by edge identifier rather than by the adjacent node's projection.
Consequently a graph could be free of literal crossings and still show a
dense fan-in, ambiguous branch hierarchy, long annotation edges, or labels
stacked against a hub. Evidence boundaries were also ordinary rounded nodes,
so their semantic level could not influence layout or Draw.io parenting.

The local implementation now uses the following sequence:

1. Validate semantic topology and node/edge roles.
2. Assign ranks and crossing-reduced orders.
3. Enlarge each rank gap from the number of channels required by the edges.
4. Allocate ports by geometry: centre-aligned edges receive the 0.5 port
   fraction, while remaining fan-in/fan-out edges are distributed around it.
   Route each edge through a deterministic orthogonal channel with obstacle
   checks. Edges in one branch/join group share the same bend column/row;
   groups whose terminal projections would overlap are split into independent
   channels.
5. Resolve labels with node/route breathing room.
6. Render SVG, Matplotlib preview and Draw.io XML from the same frozen boxes,
   ports and waypoints.
7. Run structural, clearance, accessibility and final-size visual QA.

This is a clean-room implementation of the behaviour and check categories
described in the licensed projects above. It does not import their runtime,
source files, templates or visual assets.

## Routing invariants

The router follows three visual invariants that are easy to audit in
`layout-grid.md` and in the final-size preview:

- **Aligned direct route:** when source and target port centres share an axis
  and no node blocks the segment, the route is exactly two points and is
  recorded as `direct-horizontal` or `direct-vertical`.
- **Shared branch elbow:** fan-out and fan-in edges use one stable corridor
  per group, so upper and lower elbows line up instead of forming a comb.
- **No terminal overlap:** if a shared corridor would make terminal segments
  overlap (common in dense hub diagrams), the group is deterministically
  partitioned into separate channels. A shared column never takes priority
  over readable, non-overlapping arrows.
