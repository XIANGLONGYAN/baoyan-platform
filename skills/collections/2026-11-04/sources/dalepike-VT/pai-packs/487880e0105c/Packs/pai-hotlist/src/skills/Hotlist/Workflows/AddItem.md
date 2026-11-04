# AddItem Workflow

Add a commitment to the hotlist. Supports natural language input and pre-populated fields from upstream skills.

## Trigger

User says "add to hotlist", "new commitment", or an upstream skill proposes a candidate.

## Input

Either natural language or structured fields:

**Natural language:** "add to hotlist: [item] for [person] by [date]"
**Structured (from upstream skill):**
- `item`: What was committed
- `owner`: Who is responsible (user's name or another person)
- `for`: The other party
- `deadline`: Due date (ISO format or relative like "Friday", "next week")
- `source`: Where detected (e.g., "Meeting 2026-02-20")

## Steps

### 1. Parse Input

If natural language:
- Extract the commitment description (the "what")
- Extract the person (after "for", "to", or inferred from context)
- Extract the deadline (after "by", "before", "due"). If none found, set to "TBD"
- Determine direction: if the user is the one doing the action, it goes to **My Commitments**. If someone else is doing it, it goes to **Waiting On Others**.

If structured (from upstream skill):
- Use provided fields directly
- Determine section by comparing `owner` to the user's name

### 2. Resolve Relative Deadlines

Convert relative dates to ISO format:
- "Friday" -> next Friday from today (or from meeting date if source provides one)
- "next week" -> Monday of next week
- "end of month" -> last day of current month
- If a source meeting date is provided, resolve relative to that date, not today

### 3. Generate ID

Create an 8-character deterministic ID:
1. Concatenate: `item_text + source + added_date` (today's date)
2. Hash the string (SHA-256 or similar)
3. Take the first 8 hex characters

This ensures the same commitment from the same source on the same day produces the same ID, preventing duplicates.

### 4. Check for Duplicates

Read the current HOTLIST.md. Check if an item with the same ID already exists. If so, inform the user: "This item appears to already be on your hotlist: [item]. Skip or add anyway?"

### 5. Write to HOTLIST.md

Read the current HOTLIST.md file. Insert the new row into the correct section table:

**If My Commitments:**
```markdown
| [ID] | [Item] | [To] | [Deadline] | [Source] | [Added] | Open |
```

**If Waiting On Others:**
```markdown
| [ID] | [Item] | [From] | [Deadline] | [Source] | [Added] | Open |
```

Maintain sort order: overdue first, then soonest deadline, TBD last.

Update the summary line: `> Last updated: [today] | Open: [count] ([mine] mine, [waiting] waiting)`

### 6. Sync to Contact/Stakeholder File (Optional)

If a contact or stakeholder file exists for the person (check common locations like `vault/_people/`, `stakeholders/`, or a configured path):

1. Find the `## Open Items` section in their file
2. Append: `- [ ] [Item] (due [Deadline], from [Source]) <!-- hotlist:[ID] -->`
3. If no `## Open Items` section exists, do not create one. Skip the sync and note it.

### 7. Confirm

Output confirmation:
```
Added to [My Commitments/Waiting On Others]:
  [Item] | [To/From]: [Person] | Due: [Deadline] | ID: [ID]
```

## Error Handling

- If HOTLIST.md doesn't exist, create it from the template (see `templates/HOTLIST.md`)
- If the deadline can't be parsed, set to "TBD" and note: "Couldn't parse deadline '[input]'. Set to TBD. Use 'edit hotlist [ID]' to fix."
- If duplicate detected, ask user before proceeding
