# Model Architecture Figure Contract

This contract is the local clean-room implementation of a publication-oriented
model-architecture workflow. The referenced `academic-figures-drawer` project
has no verifiable repository license, so this document copies no source,
template, image, label, or data.

## Composition

1. Write the semantic graph first: input, stage/module sequence, claimed
   contribution, and output. A stage is a rank, not a decorative container.
2. Add module detail only when it explains an operation, tensor shape,
   attention direction, feature interaction, or repeated block.
3. Keep the main tensor path visually dominant. Residual and skip edges are
   dashed, labelled, and routed through an external channel.
4. Use the same frozen node boxes, routes, and label anchors for Draw.io,
   SVG, PDF, and PNG. The `.drawio` source remains editable and canonical.

## YAML additions

```yaml
diagram:
  architecture:
    stages:
      - id: input
      - id: encoder
      - id: fusion
      - id: decoder
  nodes:
    - id: enc_block
      stage: encoder
      module: residual block
      tensor_shape: B x 128 x 32 x 32
      repeat: 3
  edges:
    - source: enc_block
      target: fusion
      kind: residual
      feedback: true
```

`stage`, `rank`, and `order` are deterministic layout metadata. `tensor` is
an alias for `tensor_shape`; `repeat`, `repeats`, and `depth` are accepted for
repeated modules. Architecture edge kinds are `skip`, `residual`, `attention`,
and `tensor` in addition to the common diagram kinds.

## Review gates

- stage columns and repeated blocks are aligned;
- the input-to-output path is readable at final size;
- tensor annotations fit inside their node's actual shape;
- skip/residual edges do not cross the primary path or obscure labels;
- attention direction and feature interaction are expressed by arrow/label
  semantics, not colour alone;
- no node budget, physical-size, font, editability, or export defect remains.
