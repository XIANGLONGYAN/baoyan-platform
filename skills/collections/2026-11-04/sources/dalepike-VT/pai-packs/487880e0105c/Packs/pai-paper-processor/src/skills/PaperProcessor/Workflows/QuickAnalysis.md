# QuickAnalysis Workflow (Fast)

## When to Use
User wants a fast summary of a paper without deep integration or file saves. Good for triage or quick reads.

## Pipeline

### Step 1: Extract Text

Same extraction logic as ProcessPaper Phase 1:
- PDF -> `pdftotext`
- DOCX/other -> `pandoc -t plain`
- Markdown/text -> Read directly
- URL -> WebFetch

### Step 2: Apply Extract Wisdom

Read `skills/CORE/Tools/fabric/Patterns/extract_wisdom/system.md` and apply it natively to the extracted text.

### Step 3: Higher Ed Implications (Brief)

Without loading the full HigherEdLens, provide 3 bullet points answering:
1. What does this mean for how faculty teach with or about AI?
2. What governance or policy question does this raise for institutions?
3. What should a higher ed leader take away from this?

### Step 4: Output

Present directly to screen (no file save unless asked):

```markdown
# Quick Summary: [Title]

**Authors:** [Authors]
**Source:** [Journal/venue/URL]

## What This Paper Does
[1-2 sentence description of the research]

## Key Ideas
[3-5 bullet points from extract_wisdom]

## Notable Quotes
[1-3 standout quotes or data points]

## Higher Ed Implications
- **Faculty:** [One sentence on faculty fluency impact]
- **Governance:** [One sentence on policy/governance impact]
- **Leadership takeaway:** [One sentence on what leaders should know]
```

If the user wants more depth after seeing the quick summary, offer to run the full ProcessPaper workflow.
