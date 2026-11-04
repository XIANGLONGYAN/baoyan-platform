# CompleteItem Workflow

Mark a hotlist item as done. Moves it to Recently Completed, syncs to contact files, and runs archive rotation.

## Trigger

User says "complete hotlist item", "mark done", "close commitment", or an upstream skill proposes closing an item.

## Input

One of:
- **By ID:** "complete hotlist a3f7c2e1"
- **By description:** "mark the budget draft as done"
- **Proposed by upstream skill:** structured with item ID and evidence

## Steps

### 1. Find the Item

Read HOTLIST.md. Search for the item:

1. **By ID:** Match the ID column exactly
2. **By description:** Search item text for the closest match. If multiple matches, present options via AskUserQuestion: "Which item did you mean?"
3. **If not found:** "No matching item found on the hotlist. Did you mean one of these?" (show open items)

### 2. Confirm Completion

If proposed by an upstream skill (auto-detected completion):
- Present via AskUserQuestion: "This appears to be done: '[Item]' (ID: [ID]). Mark as complete?"
- Only proceed if user confirms

If manual:
- Proceed directly (user explicitly asked)

### 3. Move to Recently Completed

1. Remove the row from its current section (My Commitments or Waiting On Others)
2. Add to the Recently Completed section with today's date:

```markdown
| [ID] | [Item] | [Owner] | [Today's date] | [Source] |
```

Where Owner = the person who was responsible (user's name for My Commitments items, other person for Waiting On Others items).

3. Update the summary line counts

### 4. Sync to Contact/Stakeholder File

If the item has a `<!-- hotlist:[ID] -->` marker in a contact/stakeholder file:

1. Find the matching line in the contact file
2. Check the checkbox: `- [ ]` becomes `- [x]`
3. Keep the line in place (don't delete it). The checked checkbox is the history.

If no marker found, skip. Do not error.

### 5. Archive Rotation

Check all items in Recently Completed. For any item where the Completed date is more than 14 days ago:

1. Remove from Recently Completed in HOTLIST.md
2. Append to HOTLIST-ARCHIVE.md under the appropriate month heading:

```markdown
## [Month Year]

| ID | Item | Owner | Completed | Source |
|----|------|-------|-----------|--------|
| [ID] | [Item] | [Owner] | [Date] | [Source] |
```

If the month heading doesn't exist, create it. Months are ordered newest-first.

If HOTLIST-ARCHIVE.md doesn't exist, create it from template.

### 6. Confirm

Output:
```
Completed: [Item] (ID: [ID])
  Moved to Recently Completed
  [Stakeholder file updated / No stakeholder file to update]
  [N items archived (older than 2 weeks) / No items to archive]
```

## Error Handling

- If item not found, suggest similar items
- If HOTLIST.md is empty or missing, inform user: "Your hotlist is empty. Nothing to complete."
- If archive file is missing, create it automatically
