# Backfill Workflow

Sweep existing files for open action items and import them into the hotlist. Designed for initial setup or periodic catch-up.

## Trigger

User says "backfill hotlist", "seed hotlist", "import open items".

## Input

Optional: specific file paths or glob patterns to scan. If not provided, uses configured default sources.

## Default Scan Sources

The backfill looks for two patterns in markdown files:

### Pattern 1: Open Checkboxes in "Open Items" Sections

Files with an `## Open Items` section containing unchecked items:
```markdown
## Open Items
- [ ] Some action item (from 2026-02-20)
- [ ] Another item
```

Common locations: contact/stakeholder files, project files.

### Pattern 2: Action Item Tables with Open Status

Markdown tables with an action items pattern:
```markdown
| Owner | Item | Due | Status |
|-------|------|-----|--------|
| Dale  | Send report | 2026-03-01 | open |
```

Common locations: meeting log files, project status files.

## Steps

### 1. Discover Source Files

Scan the configured paths using glob patterns. Default suggestions:
- `**/people/*.md` or `**/stakeholders/*.md` (contact/stakeholder files)
- `**/meetings/*.md` or `**/meeting-log*.md` (meeting logs)

If no paths are configured, ask the user: "Where should I look for open items? Provide file paths or glob patterns."

### 2. Extract Candidates

For each file found:

**From Open Items sections:**
- Extract text after `- [ ]`
- Look for deadline hints: `(by [date])`, `(due [date])`, `(deadline: [date])`
- Look for source hints: `(from [date])`, `(from [meeting name])`
- Determine owner: if the file is a contact/stakeholder file, the items are likely commitments involving that person
- Set missing fields to defaults: deadline = "TBD", source = "backfill", added = today

**From Action Item tables:**
- Extract Owner, Item, Due, Status columns
- Only include rows where Status = "open" or "in progress"
- Map Owner to the correct hotlist section (user's name = My Commitments, others = Waiting On Others)
- Set source = file path or meeting title if extractable

### 3. Deduplicate

Compare candidates against existing HOTLIST.md entries:
- Generate the ID for each candidate (same algorithm as AddItem)
- If an ID already exists on the hotlist, skip it
- Also check for semantic duplicates: same person + very similar item text (within reason)

### 4. Present Batch for Approval

Use AskUserQuestion with multiSelect to present all candidates:

```
"Found [N] open items to import. Select which to add to your hotlist:"

Options:
- "Send draft MOU (from sharon-pitt.md, due TBD)"
- "Review budget (from meeting-log 2026-02-15, due 2026-03-01)"
- "Migration timeline from Quinn (from meeting-log 2026-02-19, due TBD)"
...
```

If more than 20 candidates, present in batches of 15-20 with "Continue scanning?" between batches.

### 5. Write Approved Items

For each approved candidate:
1. Generate ID
2. Write to HOTLIST.md in the correct section (using AddItem logic)
3. If the source file has an existing checkbox item, add the `<!-- hotlist:[ID] -->` marker to enable future sync

Update the summary line.

### 6. Report

Output:
```
Backfill complete:
  Scanned: [N] files
  Candidates found: [N]
  Added to hotlist: [N] ([mine] mine, [waiting] waiting)
  Skipped (duplicates): [N]
  Skipped (rejected): [N]

Items with TBD deadlines: [N] - use 'edit hotlist [ID]' to set deadlines
```

## Error Handling

- No source files found: "No files found matching the configured patterns. Check your scan paths."
- No candidates found: "All files scanned but no open items detected."
- All candidates are duplicates: "All open items are already on your hotlist."
