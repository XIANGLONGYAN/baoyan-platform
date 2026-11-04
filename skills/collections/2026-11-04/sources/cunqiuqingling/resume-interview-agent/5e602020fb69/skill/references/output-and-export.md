# Output And Export

Read this file after Stage 12 and before creating files.

## Editable Package

Use one canonical base name and keep all artifacts together:

```text
resume-output/
├── resume-data.json
├── resume.md
├── resume.html
└── resume.pdf       # optional
```

`resume-data.json` is the source of truth. `resume.md` is the easiest portable text edit. `resume.html` is the editable styled source. `resume.pdf` is the fixed-layout delivery copy.

Do not promise Word-like editing inside PDF. Generate PDF as vector/text output so text remains searchable and selectable. Never use a screenshot or image-only PDF. If the user asks for DOCX and a document tool is available, generate it as an additional artifact from the confirmed data; do not make DOCX a mandatory dependency.

## Content Density

Classify density from verified content, not from the number of section headings alone:

- `sparse`: 0-2 substantial experience/project entries or fewer than about 6 evidence bullets.
- `standard`: 3-5 substantial entries or about 6-14 evidence bullets.
- `dense`: 6+ substantial entries, 15+ evidence bullets, or a long senior history.

For sparse content:

- Prefer a single-column or restrained two-column template.
- Use 12-14px body type, a clear 26-32px name, 1.45-1.65 line height, and bounded 12-28px section gaps.
- Keep sections in normal flow or center the content group subtly. Do not use unbounded `space-between` between a few sections.
- Use compact fact strips, rules, side labels, or light panels for visual balance.
- Preserve honest whitespace. Never add generic objectives, fake metrics, or unsupported responsibilities to fill the page.

For dense content, shorten repetition, prioritize target-role relevance, and use two pages for professionals before dropping body text below 10.5px.

## HTML Preflight

Before PDF export:

1. Confirm no unresolved `{{...}}` placeholders remain.
2. Confirm all user text is escaped and links use valid `http`, `https`, `mailto`, or local asset paths.
3. Confirm the intended page count and no clipped or horizontally overflowing elements.
4. Confirm headings, dates, bullets, and links remain text in the DOM.
5. Confirm sparse layouts have moderate, intentional gaps and dense layouts remain readable.
6. Confirm print preview preserves colors, white-space balance, and A4 boundaries.

If a browser or screenshot tool is available, inspect at least the first page before delivery. Correct overflow or visual imbalance before exporting.

## PDF Export

Run:

```bash
node <skill-path>/scripts/html2pdf.js <resume.html> <resume.pdf>
```

The script requires Node.js 18+ and Playwright. It first tries Playwright-managed Chromium, then an installed Chrome, Edge, or Chromium browser on macOS, Windows, or Linux. If no browser is available, run `npx playwright install chromium`. If Playwright itself is unavailable, keep the HTML and Markdown outputs and provide the exact missing prerequisite; do not replace the PDF with an image.

The converter validates unresolved placeholders, loads local assets, waits for fonts, prints backgrounds, and emits a text-based PDF. Keep HTML beside the PDF so future edits can be regenerated reliably.

## Revision Loop

For every add/change/delete/translate/tailor request:

1. Update `resume-data.json` and increment `interview_state.revision`.
2. Rebuild Markdown and HTML from the canonical data.
3. Run HTML preflight again.
4. Rebuild PDF if one already exists or the user requests it.
5. Report changed files and preserve previous template/colors unless explicitly changed.

When the Agent cannot write files, output the updated Markdown and complete HTML in the conversation and retain the same logical revision flow.
