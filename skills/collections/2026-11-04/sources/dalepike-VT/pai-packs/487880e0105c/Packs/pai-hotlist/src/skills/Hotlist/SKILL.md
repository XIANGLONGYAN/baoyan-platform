---
name: Hotlist
description: Centralized commitment and action item tracker. Tracks what you owe others and what others owe you, with deadline sorting and stakeholder sync. USE WHEN user says "hotlist", "commitments", "what do I owe", "what's overdue", "add to hotlist", "show hotlist", "complete hotlist", "edit hotlist", "backfill hotlist", or asks about open action items and deadlines.
---

# Hotlist

Centralized commitment tracker that maintains a single view of what you've promised to others (My Commitments) and what others have promised to you (Waiting On Others). Integrates with meeting processors and inbox processors to auto-suggest candidates, with user approval before anything lands on the hotlist.

## Workflow Routing

| Workflow | Trigger | File |
|----------|---------|------|
| **AddItem** | "add to hotlist", "new commitment", "I promised [person] I would" | `Workflows/AddItem.md` |
| **CompleteItem** | "complete hotlist item", "mark done", "close commitment", "[item] is done" | `Workflows/CompleteItem.md` |
| **ViewHotlist** | "show hotlist", "what do I owe", "what's overdue", "hotlist for [person]", "commitments this week" | `Workflows/ViewHotlist.md` |
| **EditItem** | "edit hotlist item", "change deadline", "update hotlist" | `Workflows/EditItem.md` |
| **Backfill** | "backfill hotlist", "seed hotlist", "import open items" | `Workflows/Backfill.md` |

## Data Model

Each hotlist item contains:

| Field | Description | Example |
|-------|-------------|---------|
| ID | 8-char deterministic hash (item text + source + added date) | `a3f7c2e1` |
| Item | What was committed | "Send draft MOU" |
| To/From | The other party in the commitment | "Sharon P." |
| Deadline | When it's due (ISO date or "TBD") | `2026-02-28` |
| Source | Where the commitment was detected | "Meeting 2026-02-20" |
| Added | When it hit the hotlist | `2026-02-20` |
| Status | Current state | Open, In Progress, Done |

## Sort Order

Within each section: overdue items first (oldest-overdue to newest-overdue), then future deadlines soonest-first. Items with "TBD" deadline sort last.

## ID Generation

IDs are deterministic: first 8 characters of a hash of `item_text + source + added_date`. This means the same commitment from the same source on the same day always produces the same ID, enabling deduplication.

## Stakeholder/Contact File Sync

When adding an item, the skill optionally syncs to a contact or stakeholder file if one exists:

```markdown
## Open Items
- [ ] Send draft MOU (due 2026-02-28, from Meeting 2026-02-20) <!-- hotlist:a3f7c2e1 -->
```

The `<!-- hotlist:ID -->` comment enables reliable matching for completion sync.

## Integration with Upstream Skills

Meeting processors and inbox processors can propose candidates to the Hotlist after extracting action items. The pattern:

1. Upstream skill extracts action items as usual
2. At end of processing, it presents candidates via AskUserQuestion with multiSelect
3. User approves which items to add
4. For each approved item, invoke the AddItem workflow with pre-populated fields

See `examples/integration-snippet.md` for a concrete example.

## Archive

Completed items stay in "Recently Completed" for 2 weeks, then move to a separate archive file grouped by month. The archive preserves history without cluttering the active view.

## Examples

**Example 1: Manual add**
```
User: "Add to hotlist: send budget draft to Mark by Friday"
-> Invokes AddItem workflow
-> Generates ID, determines "My Commitments" (user is owner)
-> Writes to HOTLIST.md, syncs to Mark's contact file
-> Confirms: "Added to My Commitments: send budget draft to Mark (due 2026-02-28)"
```

**Example 2: View with filter**
```
User: "What's overdue on my hotlist?"
-> Invokes ViewHotlist workflow
-> Reads HOTLIST.md, filters to items past deadline
-> Renders overdue items from both sections
```

**Example 3: Complete an item**
```
User: "Mark the budget draft as done"
-> Invokes CompleteItem workflow
-> Finds matching item by description
-> Moves to Recently Completed with today's date
-> Checks off corresponding item in stakeholder file
-> Runs archive rotation (items > 2 weeks old archived)
```
