# EditItem Workflow

Modify an existing hotlist item. Update deadline, status, item text, or the assigned person.

## Trigger

User says "edit hotlist item", "change deadline", "update hotlist", or specifies a change to an existing item.

## Input

- **By ID:** "edit hotlist a3f7c2e1: deadline 2026-03-15"
- **By description:** "change the budget draft deadline to next Friday"
- **Field + value:** deadline, status, item text, person

## Steps

### 1. Find the Item

Read HOTLIST.md. Search for the item by ID or description match (same logic as CompleteItem Step 1). If ambiguous, present options via AskUserQuestion.

### 2. Determine What to Change

Parse the edit request. Supported changes:

| Field | Example Input | Result |
|-------|---------------|--------|
| Deadline | "deadline 2026-03-15", "due next Friday" | Update Deadline column |
| Status | "mark in progress", "set to in progress" | Update Status column (Open -> In Progress) |
| Item text | "rename to 'Send revised MOU'" | Update Item column |
| Person | "change to David D." | Update To/From column |

If the edit isn't clear, ask: "What would you like to change about '[Item]'?"

### 3. Apply the Change

Update the matching row in HOTLIST.md. Maintain table alignment.

If changing the deadline:
- Resolve relative dates (same logic as AddItem Step 2)
- Re-sort the section to maintain deadline order

If changing status to "Done":
- Redirect to CompleteItem workflow instead

Update the `Last updated` timestamp in the summary line.

### 4. Sync to Contact/Stakeholder File

If a `<!-- hotlist:[ID] -->` marker exists in a contact file:
- Update the corresponding line to reflect the change
- For deadline changes: update the `(due [date]...)` portion
- For item text changes: update the description text

### 5. Confirm

Output:
```
Updated hotlist item [ID]:
  [Field]: [old value] -> [new value]
  [Stakeholder file synced / No stakeholder file to update]
```

## Error Handling

- Item not found: suggest similar items
- Invalid status value: "Valid statuses are: Open, In Progress. To mark as Done, use 'complete hotlist [ID]'."
- Invalid date: "Couldn't parse '[input]' as a date. Use YYYY-MM-DD format or relative dates like 'next Friday'."
