# Task: Material Integration

## Scope

Merge chat logs, emails, notes, or voice dumps into an existing or new paper — "vibe writing" done with scholarly rigor.

## Workflow

1. **Inventory** — list all materials; tag as: endorsed idea / draft text / reference / discard
2. **Endorsement filter** — from chat logs, only integrate what the user clearly agreed to; flag ambiguous parts
3. **Placement map** — which section each piece belongs to
4. **Integrate** — rewrite in paper voice with transitions (not paste)
5. **Compile** — fix LaTeX errors before reporting done

## Rules

- Preserve user's technical claims; improve prose, don't change meaning without asking
- New citations from chat must go through verification protocol
- Contradictions with existing paper → flag for user, don't silently resolve
- Privacy: redact names/emails/IDs unless user confirms inclusion

## Per integration output

1. Updated `.tex` section(s)
2. Integration log:

```markdown
## Integrated
- [source] → [section]: [what and why]

## Omitted (needs confirmation)
- [source excerpt]: [reason]

## New citations added
- [key]: [verification status]
```

## Related

See [writing-quality.md](../references/writing-quality.md) for voice matching.
