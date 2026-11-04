# ViewHotlist Workflow

Read and render the hotlist with optional filtering.

## Trigger

User says "show hotlist", "what do I owe", "what's overdue", "hotlist for [person]", "commitments this week".

## Input

Optional filter:
- **By person:** "hotlist for Sharon" -> filter To/From columns
- **By timeframe:** "hotlist this week" -> filter by deadline range; "overdue items" -> past deadline only
- **No filter (default):** Show everything

## Steps

### 1. Read HOTLIST.md

Read the full file. If it doesn't exist, inform user: "No hotlist found. Create one with 'add to hotlist: [item]'."

### 2. Parse Tables

Extract items from both My Commitments and Waiting On Others tables. For each item, determine:
- Is it overdue? (deadline is a valid date AND is before today)
- Is it due soon? (deadline is within the next 7 days)
- Is the deadline TBD?

### 3. Apply Filter

**By person:** Keep only items where the To or From column matches the person name (case-insensitive, partial match OK: "Sharon" matches "Sharon P." or "Sharon Pitt")

**By timeframe:**
- "this week" -> items with deadline between today and end of current week (Sunday)
- "overdue" -> items with deadline before today
- "next week" -> items with deadline in next Mon-Sun range
- "due today" -> items with deadline = today

**No filter:** Keep all items

### 4. Render Output

Present the hotlist in a clean, readable format:

```
# HOTLIST - Active Commitments
> [count] open items ([mine] mine, [waiting] waiting) | Last updated: [date]

## My Commitments
[OVERDUE] Send draft MOU -> Sharon P. | Due: 2026-02-20 | ID: a3f7c2e1
Review budget proposal -> Mark N. | Due: 2026-03-01 | ID: b8e4d1a9
Submit grant application -> Committee | Due: TBD | ID: e5f2a1b3

## Waiting On Others
Migration timeline <- Quinn W. | Due: 2026-03-05 | ID: c2a9f4b7

## Recently Completed (last 2 weeks)
Submit protocol (Mark N.) | Completed: 2026-02-22
```

Format notes:
- Overdue items prefixed with `[OVERDUE]`
- My Commitments use `->` arrow (I'm sending/doing toward them)
- Waiting On Others use `<-` arrow (they're sending/doing toward me)
- Keep it scannable. One line per item.

### 5. Summary

If any items are overdue, add a summary line:
```
⚠ [N] overdue items need attention
```

## Error Handling

- Empty hotlist: "Your hotlist is empty. Add items with 'add to hotlist: [item]'."
- No matches for filter: "No hotlist items match '[filter]'. Showing all items instead." Then render full hotlist.
