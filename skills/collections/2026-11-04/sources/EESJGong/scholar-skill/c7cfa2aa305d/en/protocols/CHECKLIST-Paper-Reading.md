# Paper Reading Startup Checklist

**Version**: v2.1  
**Last Updated**: 2026-03-18  
**Purpose**: must be completed before every paper-reading task

---

## Pre-Launch Checklist (Read Before Starting)

### 1. Confirm the Reading Level

- [ ] `L1` quick triage (5 minutes) -> `P2` papers
- [ ] `L2` standard reading (45 minutes) -> `P1` papers
- [ ] `L3` deep reading (2.5 hours) -> `P0` papers

**Priority basis**
- `P0`: directly relevant to the core direction (`CAD Generation` / `Physical AI`)
- `P1`: directionally relevant, with transferable technical value
- `P2`: peripheral relevance, mainly for knowledge expansion

---

### 2. Confirm the Paper Is Actually Accessible

- [ ] the PDF is downloaded or the ArXiv URL is valid
- [ ] supplementary materials are available if needed
- [ ] the code repository has been located if needed

**Important**: if the full paper cannot be obtained, **skip it instead of creating speculative notes**. This is part of the academic-integrity rule.

---

### 3. Confirm the Obsidian Path

- [ ] the Obsidian vault path is correct
- [ ] the target note folder exists (`1-Papers/By-Topic/{Topic}/`)
- [ ] the memory folders exist (`memory/semantic/`, `memory/procedural.md`, and so on)

---

### 4. Confirm the Time Budget

- [ ] `L1`: reserve 5 minutes
- [ ] `L2`: reserve 45 minutes
- [ ] `L3`: reserve 2.5 hours

**Important**: do not compress the reading time. Quality matters more than speed.

---

### 5. Confirm the Output Requirements

#### `L1` Output
- [ ] one-sentence summary (within 50 words)
- [ ] priority rating (`P0` / `P1` / `P2`)
- [ ] `potential_memory` marker (`true/false + reason`)

#### `L2` Output
- [ ] standard note (3-5 KB)
- [ ] 3-5 Semantic Memories
- [ ] 1-2 Episodic Memories
- [ ] 1 candidate Procedural Memory
- [ ] every memory has an `action` field
- [ ] links to prior knowledge are described (standalone is allowed if no link exists)

#### `L3` Output
- [ ] all `L2` requirements are satisfied
- [ ] deep note completed (10-15 KB)
- [ ] resident vs retrieval memory split completed
- [ ] at least one prior knowledge group revised or evaluated
- [ ] at least 2-3 procedural rules distilled
- [ ] conflicts, time evolution, or deprecated knowledge marked
- [ ] answer: "How does this paper change my knowledge structure?"

---

### 6. Confirm Tools Are Ready

- [ ] `arxiv-watcher` / `academic-research-hub` available
- [ ] `obsidian-direct` available
- [ ] `tavily_extract` available if web extraction is needed
- [ ] `pdf` tool available if PDF parsing is needed

---

### 7. Confirm Notification Settings

- [ ] Feishu notifications are configured if needed
- [ ] L3 milestone notifications are enabled (25% / 50% / 75%)
- [ ] completion report notifications are enabled

---

## Launch Confirmation

After all checks are complete, respond with:

```text
OK checklist complete
- Reading Level: L{1|2|3}
- Priority: P{0|1|2}
- Time Budget: {5|45|150} minutes
- Paper Accessible: yes/no
- Start reading
```

---

## Exception Handling

### Paper cannot be retrieved
- Action: skip it and record the reason; do not create speculative notes
- Report: explain to the owner why the paper could not be accessed

### Obsidian path does not exist
- Action: create the folder structure automatically
- Report: tell the owner once the setup is done

### Memory extraction fails
- Action: degrade to `L1` output and record the error log
- Report: analyze the failure reason and suggest a fix

### Knowledge conflict detected
- Action: mark it as `contradict` and leave it for weekly consolidation
- Report: if the conflict is high impact, notify the owner immediately

---

**Checklist Author**: Scholar Agent  
**Approver**: Shengjie  
**Effective Date**: 2026-03-18
