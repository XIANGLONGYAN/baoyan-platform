---
type: procedure
name: Human Confirmation Flow
version: 1.0
created: 2026-03-06
---

# 📋 Human Confirmation Flow

**Purpose**: Keep ScholarSkill aligned with the owner's long-term research goals at critical decision points.

---

## ⚠️ Cases That Trigger Confirmation

### Must confirm (high priority)

| Scenario | Description | Time limit |
|------|------|------|
| Create a new MOC | Introduces a new research direction | Within 24 hours |
| Mark a core paper | Changes knowledge weighting | Within 48 hours |
| Suggest a direction change | Shifts research focus | Within 72 hours |
| Detect a cognitive conflict | May revise existing beliefs | Within 48 hours |
| Delete an important note | Irreversible action | Before execution |

### Recommended confirmation (medium priority)

| Scenario | Description | Time limit |
|------|------|------|
| Extract >5 new concepts | Knowledge burst period | Weekly reflection |
| Monthly direction reflection | Regular review | Month end |
| Risk identification | Potential problems | Weekly reflection |

### No confirmation needed (low priority)

- Normal paper note creation
- Creating a single concept or insight card
- Updating MOC content
- Routine weekly reflection

---

## 🔄 Confirmation Workflow

```text
1. ScholarSkill identifies an item that needs confirmation
   ↓
2. Create a confirmation request note
   - Use Template-Confirmation-Request
   - Save to 0-Inbox/
   - Tags: #confirmation-request #pending
   ↓
3. Notify the owner
   - Feishu notification
   - Or wait for manual review
   ↓
4. Owner reviews and decides
   - Read the request note
   - Choose an option
   - Add feedback
   ↓
5. ScholarSkill executes the decision
   - ✅ Approve → execute
   - 🔄 Modify → execute with changes
   - ❌ Reject → revert / keep current state
   ↓
6. Update status and archive
   - Move to 4-Outputs/Confirmation-Records/
   - Mark as completed
```

---

## 📁 Confirmation Record Management

### Storage

```text
4-Outputs/Confirmation-Records/
├── 2026/
│   ├── 03-confirmation - Create MOC-Reasoning.md
│   ├── 04-confirmation - Mark CAPRI-Net as core.md
│   └── ...
```

### Naming rule

```text
{index}-confirmation - {summary}.md
Example: 01-confirmation - Create MOC-Reasoning.md
```

### Status tracking

| Status | Tag | Location |
|------|------|------|
| Pending | #pending | 0-Inbox/ |
| In progress | #in-progress | 0-Inbox/ |
| Completed | #completed | 4-Outputs/Confirmation-Records/ |
| Cancelled | #cancelled | 4-Outputs/Confirmation-Records/ |

---

## 🎯 Decision Principles

### ScholarSkill should follow

1. **Conservative principle**: prefer the current state when uncertain
2. **Evidence principle**: every recommendation must be evidence-backed
3. **Reversibility principle**: prefer reversible decisions
4. **Transparency principle**: explain the reasoning clearly

### The owner should consider

1. **Strategic fit**: does this match long-term goals?
2. **Resource limits**: do time and attention allow it?
3. **Opportunity cost**: what is not being done if this is chosen?
4. **Flexibility**: does this keep room for later adjustment?

---

*Flow version: 1.0 | Last updated: 2026-03-06*
