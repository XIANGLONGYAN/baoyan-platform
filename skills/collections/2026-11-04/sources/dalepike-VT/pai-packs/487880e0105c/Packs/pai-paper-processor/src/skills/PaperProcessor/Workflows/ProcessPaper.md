# ProcessPaper Workflow (Full Pipeline)

## When to Use
User wants a comprehensive analysis of an academic paper with save options.

## Pipeline

### Phase 1: Acquire & Extract

1. **Determine input type** from what the user provided:
   - File path ending in `.pdf` -> use image pipeline (always — skip text extraction tools)
   - File path ending in `.docx`, `.odt`, etc. -> use `pandoc -t plain`
   - File path ending in `.md` or `.txt` -> Read directly
   - URL -> use WebFetch to retrieve content

2. **Extract text:**
   ```bash
   # For DOCX/other non-PDF formats only
   pandoc "<file_path>" -t plain

   # For PDF: always use the image pipeline (see step 3)
   ```

3. **PDF extraction — always use the image pipeline:**
   Rasterize the PDF to images at high resolution (300 DPI or equivalent), then
   use the AI's built-in vision capability to read each page image directly.

   ```bash
   # Example using ghostscript (any PDF rasterizer at 300 DPI works)
   gs -q -dNOPAUSE -dBATCH -dSAFER -sDEVICE=png16m -r300 \
      -sOutputFile=/tmp/paper_page_%03d.png "<file_path>"
   ```

   Read each image file using the Read tool (or equivalent vision capability).
   Do NOT use text-extraction tools (pdftotext, tesseract, or similar OCR) —
   these fail on scanned documents, produce garbled text, and generate unreliable
   quotes. The vision approach handles book spreads, two-column layouts,
   figures with captions, and handwriting that text extraction cannot.

   **After reading all pages, produce a clean markdown transcript** of the full
   text before proceeding to analysis. This transcript:
   - Preserves section headings, paragraph structure, and list formatting
   - Captures direct quotes verbatim as read from the page images
   - Notes any pages that were unreadable or had scan artifacts
   - Becomes the authoritative text source for all subsequent phases

4. **Extract metadata** from the text:
   - Title (usually first prominent heading or from metadata)
   - Authors
   - Publication date
   - Journal/venue/source
   - Abstract (if present)

### Phase 2: Analyze with Fabric Patterns

Apply these patterns sequentially. Read each pattern's system prompt and apply it natively (no CLI spawn).

1. **`analyze_paper`** - Read `skills/CORE/Tools/fabric/Patterns/analyze_paper/system.md`, then apply to the extracted text.
   - Produces: quality ratings (novelty, rigor, empiricism), grade, methodology notes

2. **`extract_wisdom`** - Read `skills/CORE/Tools/fabric/Patterns/extract_wisdom/system.md`, then apply to the extracted text.
   - Produces: key ideas, insights, quotes, recommendations

### Phase 3: Higher Education Lens

1. **Read** `skills/PaperProcessor/HigherEdLens.md` for analysis domains and guiding questions.

2. **Apply each domain** to the paper's findings:
   - Faculty Digital Fluency: implications for faculty capabilities
   - Academic AI Governance: policy and ethics implications
   - Higher Education Implications: teaching, learning, institutional strategy
   - Student Impact: effects on student experience and outcomes

3. **Translate terminology** using the translation guide if the paper uses industry framing.

### Phase 4: Output

Produce this structured document:

```markdown
# Paper Analysis: [Title]

**Authors:** [Authors]
**Date:** [Publication date]
**Source:** [Journal/venue/URL]
**Analyzed:** [Today's date]

## Summary
[2-3 sentence overview of the paper's contribution]

## Paper Quality Assessment
[From Fabric analyze_paper: novelty/rigor/empiricism ratings, grade, methodology notes]

## Key Findings
[5-7 bullet points of the most important findings]

## Higher Education Implications

### Faculty Digital Fluency
[What this means for faculty capabilities and development]

### Academic AI Governance
[Policy, ethics, and governance implications]

### Teaching & Learning
[Direct impacts on pedagogy, assessment, curriculum]

### Institutional Strategy
[What leaders should consider]

## Key Quotes & Data
[Notable quotes, statistics, or data points worth remembering]

## Next Steps
[Suggest: save analysis, create a note, share with a colleague, or follow up on a finding]
```

### Phase 5: Save & Integrate

After presenting the analysis, explicitly offer all three options:

**Scan available topics:**
```bash
ls resources/
```
Use the directory names returned to select the best topic match for this paper.

**Present this menu:**

```
What would you like to do with this analysis?

1. Save analysis — store to resources/[topic]/paper-analyses/YYYY-MM-DD-[short-title]-analysis.md
2. Create a note — save the analysis as a standalone reference note in your notes system
3. Save source paper — file the original paper in your reference library

You can choose any combination, or none.
```

- For option 1: confirm the proposed topic folder before saving; offer to change it if wrong
- For option 2: adapt to whatever notes system the user has configured (Obsidian, plain markdown, etc.)
- For option 3: ask for confirmation that the paper isn't already saved

Do not auto-save or auto-execute any of these. Wait for the user's selection.

## Error Handling

| Issue | Response |
|-------|----------|
| Vision pipeline page is unreadable | Note the page, continue with remaining pages; flag in transcript |
| Paper is behind a paywall (URL) | Report and ask for local file |
| Fabric pattern file not found | Report which pattern is missing; proceed with available patterns |
| No `resources/` directory found | Default save path to current directory; note the issue |
