# Integration Snippet: Proposing Hotlist Candidates from a Meeting Processor

This shows how an upstream skill (meeting processor, inbox processor, etc.) can propose action items as hotlist candidates after processing.

## Pattern

Add this step at the end of your processing workflow, after action items have been extracted.

### Step: Propose Hotlist Candidates

After extracting action items into the standard table format:

```markdown
### Action Items
| Owner | Item | Due | Status |
|-------|------|-----|--------|
| Dale | Send draft MOU to Sharon | 2026-02-28 | open |
| Quinn | Provide migration timeline | 2026-03-05 | open |
| Dale | Review budget proposal | next meeting | open |
```

Present them as hotlist candidates:

```
Use AskUserQuestion with multiSelect:

Question: "Add these commitments to your Hotlist?"
Options:
  - "[My Commitment] Send draft MOU to Sharon (due 2026-02-28)"
  - "[Waiting On] Quinn: Provide migration timeline (due 2026-03-05)"
  - "[My Commitment] Review budget proposal (due: next meeting)"
```

For each approved item, invoke the Hotlist AddItem workflow:

```
Read Workflows/AddItem.md and execute with:
  item: [item text from action items table]
  owner: [owner from table]
  for: [the other party - inferred from item text or meeting context]
  deadline: [due from table, resolved to ISO date using meeting date as reference]
  source: "Meeting [meeting date] - [meeting title]"
```

### Owner Inference

- If Owner = the user's name -> goes to **My Commitments**
- If Owner = anyone else -> goes to **Waiting On Others**
- If Owner is ambiguous (e.g., "Team") -> ask user which section

### Deadline Resolution

When the meeting transcript says "by Friday" or "next meeting":
- Resolve relative to the **meeting date**, not the processing date
- "next meeting" -> look up the next occurrence of this recurring meeting, or set to "TBD" if unknown
- If no deadline stated, set to "TBD"

### Completion Detection (Optional)

After extracting action items, cross-reference against open HOTLIST items:

1. Read HOTLIST.md
2. For each open item, check if a new action item mentions it being done:
   - Same stakeholder + semantically similar description
   - Phrases like "completed", "done", "sent", "submitted", "finished"
3. If a match is found, propose closing via AskUserQuestion:
   "This appears to be done: '[item]' (ID: [ID]). Mark as complete?"

Always require user confirmation. Never auto-close.
