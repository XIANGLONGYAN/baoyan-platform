# Agent Deck Spec Reference

The skill's compact input format is intentionally simpler than full `DeckSchema`.

Required top-level fields:

- `title`: deck title.
- `slides`: at least one slide.

Optional top-level fields:

- `templateId`: defaults to `academic-defense`.
- `subtitle`: used in generated metadata and cover-style content.
- `sources`: collected material snippets. Usually produced by `npm run materials:collect`.

Slide fields:

- `title`: slide title.
- `layout`: one of the full local layout set: `cover`, `toc`, `section`, `content`, `chart`, `summary`, `thanks`, `two-column`, `three-column`, `image-left`, `image-right`, `image-grid`, `quote`, `timeline`, `process`, `comparison`, `swot`, `agenda-detail`, `case-study`, `team`, `roadmap`, `kpi-dashboard`, `data-table`, `numbered-list`, `problem-solution`, `pros-cons`, `pyramid`, `matrix`, `cycle`, `flow`, `callout`, `appendix`, `photo-caption`, `big-number`, `split-title`, `closing-contact`.
- `bullets`: string array for content pages.
- `image`: `{ "src": string, "alt": string, "caption"?: string, "placement"?: "left" | "right" | "top" | "background" | "auto" }`.
- `table`: array of rows, where each row is an array of strings.
- `chart`: `{ "title": string, "labels": string[], "values": number[] }`.
- `notes`: speaker notes.

Cover images:

- If a `cover` slide has no `image`, compose automatically uses the selected template's default cover background.
- Provide a cover `image` only when intentionally overriding the template background with a topic-specific or user-provided image.

Text budget:

- Slide `title` is a short label, normally 6-18 Chinese characters. Do not put paragraphs in titles.
- Card/matrix/timeline/process bullets should be short, normally 16-34 Chinese characters each.
- Image-left/image-right pages should use one short headline and 3-5 bullets, usually under 180 Chinese characters total.
- Only use image layouts (`image-left`, `image-right`, `image-grid`, `photo-caption`) when a real `image` object is present.
- Never create a large blank image placeholder. If there is no image, change to `content`, `quote`, `comparison`, or `matrix`.
- Split long source paragraphs across multiple slides instead of shrinking everything into one slide.
- If a bullet exceeds 45 Chinese characters, split it, summarize it, or change to a content/table page.
- Do not place dense text over busy images unless a solid or translucent panel is behind it.
- The parser rejects foreground image layouts without images, overly long slide titles, oversized compact-layout bullets, and long table cells.

Recommended slide count:

- Quick classroom/report deck: 6-8 slides.
- Academic defense/work report: 8-12 slides.
- Public-sector or red-theme report: 8-14 slides.

Material flow:

1. Run `npm run materials:collect -- --input <path> --output <materials.json> --context <context.txt>`.
2. Read `context.txt`.
3. Create a deck spec that reflects the material structure, not just a generic outline.
4. Run `npm run deck:compose -- --spec <spec.json> --pptx <out.pptx> --json <deck.json>`.
