# Paper Reading and Knowledge Internalization Protocol v2.1

**Created**: 2026-03-07  
**Last Updated**: 2026-03-07  
**Scope**: academic paper reading, note management, long-term knowledge internalization  
**Replaces**: v1.0

---

## Quick Reference (Read Before Execution)

**Startup checklist**: `CHECKLIST-Paper-Reading.md` - must be completed before every reading task.

**Core requirements**

| Level | Duration | Notes | Memory Output | Best For |
|------|------|------|------|------|
| **L1** | 5 min | ~500 words | `potential_memory` marker | `P2` screening |
| **L2** | 45 min | 3-5 KB | 5-8 items (3-5 Semantic + 1-2 Episodic + 1 Procedural) | `P1` standard reading |
| **L3** | 2.5 h | 10-15 KB | knowledge upgrade + old-knowledge revision + 2-3 procedural rules | `P0` deep reading |

**Priority routing**
- **P0** (core relevance) -> `L3` deep reading -> directly related to `CAD Generation` / `Physical AI`
- **P1** (directional relevance) -> `L2` standard reading -> technically transferable
- **P2** (peripheral relevance) -> `L1` screening -> mainly for knowledge expansion

**Memory storage** (inside the Obsidian vault)
- `memory/semantic/` - Semantic Memory (topic-based files)
- `memory/procedural.md` - Procedural Memory (single file)
- `memory/inbox/` - temporary memory outputs from `L2`, waiting for consolidation
- `memory/episodic/` - Episodic Memory (organized by date / paper)

**Important**
1. all memories must stay inside the Obsidian vault; do **not** use `/workspace/.../memory/`
2. **academic integrity rule**: every memory must come from the real paper text, never fabricated inference
3. **paper access check**: if the full paper cannot be obtained, skip it instead of creating speculative memories

---

## Protocol Overview

This protocol defines the paper reading and knowledge internalization flow for a research-oriented agent.

The goal is no longer just to generate static paper notes. The agent must transform high-value information into **callable, revisable, linkable long-term memory**, and actively reuse it during future research, writing, topic selection, surveys, and design work.

This protocol uses a **two-layer structure**:
1. **Reading layer**: continues the `L1` / `L2` / `L3` graded reading standard
2. **Memory layer**: adds extraction, linking, consolidation, and retrieval across Semantic / Episodic / Procedural memory

---

## Overall Goal

After each paper, the agent must complete **two outputs at the same time**.

### A. Document Output
- generate an Obsidian paper note that follows the template

### B. Memory Output
- update the long-term memory system, including:
  - **Semantic Memory**: facts, concepts, methods, conclusions, relations
  - **Episodic Memory**: questions, misunderstandings, judgments, corrections, and validation processes during this reading
  - **Procedural Memory**: reusable reading rules, evaluation heuristics, validation routines, and writing frames for future similar papers

---

## Long-Term Memory Definitions

### 1. Semantic Memory

Used to store relatively stable and reusable academic knowledge.

**Includes**
- core paper concepts
- method mechanisms
- key experimental conclusions
- relations to other papers, concepts, or tasks
- scope limits and failure conditions

**Examples**
- "HippoRAG 2 emphasizes associative memory and multi-hop retrieval"
- "This method belongs to the world-model-based planning paradigm"
- "This result only holds on a specific benchmark"

---

### 2. Episodic Memory

Used to store experience from this specific reading episode.

**Includes**
- initial interpretation
- misunderstanding points
- critical questions
- correction paths
- validation results
- counterintuitive findings during reading

**Examples**
- "Initially confused belief state with world model; corrected during this reading"
- "Misread the statistical basis of Table 3; clarified it after checking the appendix"

---

### 3. Procedural Memory

Used to store reusable methods and rules for future reading.

**Includes**
- standard inspection sequence for a paper type
- criteria for deciding whether a method is transferable
- framework for evaluating experiment credibility
- repeatable routines for turning papers into research inspiration

**Examples**
- "When reading a world-model paper, always inspect representation, transition, planning, and learning signal separately"
- "If the paper lacks statistical significance and failure cases, lower the trust level by default"

---

## Tiered Reading Standard

### `L1`: Quick Triage (5 minutes)

**Goal**: quickly judge the value of a paper and decide whether it deserves a long-term memory entry.

**Read**
- title, authors, affiliation
- abstract
- TL;DR if available
- quick figure scan (Figure 1 first)

**Output**
- one-sentence summary (within 50 words)
- priority rating (`P0` / `P1` / `P2`)
- whether to upgrade to `L2` / `L3`
- **memory-entry marker**

#### `L1` Memory Entry Rule

If the paper matches any of the following, mark `potential_memory: true`:
- proposes a new paradigm or framework
- strongly related to the core research direction
- creates a strong connection point with the existing knowledge graph
- may revise an existing conclusion

**Simplified `L1` memory output**
```yaml
potential_memory: true/false
reason: one sentence explaining why it is worth remembering
```

**Note**: `L1` only marks the possibility. Real memory creation is deferred until `L2` confirms it.

---

### `L2`: Standard Reading (45 minutes) - Daily Default

**Goal**: understand the core contribution and complete the first structured knowledge internalization.

**Time change**: 30 minutes -> **45 minutes** (memory extraction included)

**Read**
- everything in `L1`, plus:
- introduction
- core method section
- experiment setup and main results
- conclusion and limitations

**Note template**: `templates/Template-Paper-Note-L2.md`

#### `L2` Output

**Document output**
- standard paper note (~3-5 KB)
- 3 questions

**Memory output**
- **Semantic Memories**: 3-5 items (core claims, not every detail)
- **Episodic Memories**: 1-2 items (only key misunderstandings / corrections)
- **Procedural Memories**: 1 candidate if available
- **Total**: 5-8 items (feasible within 45 minutes)

---

### `L3`: Deep Reading (2.5 hours) - High-Value Paper Standard

**Goal**: deeply understand method details and complete knowledge upgrades, rule distillation, and conflict revision.

**Time change**: 2 hours -> **2.5 hours** (memory upgrade included)

**Read**
- everything in `L2`, plus:
- full method details (equations, algorithms, implementation)
- deep experiment analysis (tables, measurement basis, significance)
- supplementary material / appendix
- deep comparison to related work
- OpenReview discussion if available
- official code review if available

**Note template**: `templates/Template-Paper-Note-L3.md`

#### `L3` Output

**Document output**
- deep reading note (~10-15 KB)
- 5-8 questions
- target validation rate above 60%
- full critical-analysis section

**Memory output** (knowledge upgrade)

1. **Resident rule decision**
   - decide what should become resident memory blocks
   - standard: used often, strongly constrains the research direction, should not require repeated lookup

2. **Retrieval memory decision**
   - decide what should remain retrieval-oriented memory only
   - standard: detail-heavy, evidence-heavy, low-frequency use, likely to change with future literature

3. **Old knowledge revision**
   - classify the impact on existing knowledge as:
     - `add`
     - `merge`
     - `update`
     - `contradict`
     - `deprecate`

4. **Procedural rule distillation**
   - output at least 2-3 reusable Procedural Memories
   - checklist for reading similar papers
   - fixed framework for evaluating experiment credibility
   - repeatable routine for turning this paper type into research inspiration

---

## Priority Rating Standard

### `P0`: Core Relevance (Upgrade to `L3`)

**Criteria**
- directly related to the current research direction
- method is highly transferable
- high-impact work
- worth reproducing or extending

**Reading strategy**: `L3` deep reading + knowledge upgrade

**Example**: Style2Shape (directly relevant to CAD generation, with transferable hybrid representations)

---

### `P1`: Directional Relevance (`L2`)

**Criteria**
- related to the research direction but not core
- technically worth borrowing from
- worth understanding to build the knowledge network

**Reading strategy**: `L2` standard reading + first structured memory extraction

**Example**: Fracture-GS (3D vision related, but not part of the core generation direction)

---

### `P2`: Peripheral Relevance (`L1`)

**Criteria**
- indirectly related to the research direction
- mainly useful for broad knowledge expansion
- may be useful later, but not now

**Reading strategy**: `L1` quick triage; if the memory-entry condition is triggered, mark `potential_memory: true`

**Example**: purely theoretical papers or distant application domains

---

## Relation Linking Rules

### Relation Types

| Relation | Meaning | Example |
|------|------|------|
| `supports` | supports | a new experiment supports an old conclusion |
| `contradicts` | conflicts | a new conclusion disagrees with an old one |
| `extends` | extends | extends a method to a new domain |
| `specializes` | specializes | optimization for a specific scenario |
| `similar_to` | similar | similar method idea |
| `useful_for` | useful for | the method can help with a task |
| `risky_for` | risky for | the method may fail in a scenario |
| `standalone` | no current link | allowed at first, to be linked during weekly consolidation |

### Execution Rules

- **L2**: `standalone` memories are allowed when the memory base is still sparse
- **L3**: at least one explicit connection must be created
- **Weekly consolidation**: connect `standalone` memories back into the knowledge graph

---

## Memory Consolidation Mechanism (Weekly)

### Time Budget: 60-90 minutes

### `P0` Tasks (must complete, 30 minutes)

- [ ] merge duplicate memories
- [ ] mark conflicting conclusions
- [ ] output 3 stable rules for the week

### `P1` Tasks (recommended, 30 minutes)

- [ ] distill cross-paper patterns
- [ ] update resident memory blocks
- [ ] mark deprecated knowledge

### `P2` Tasks (if time allows, 30 minutes)

- [ ] improve relation linking
- [ ] downgrade old rules
- [ ] update project-level memory

---

## Quality Checklist

### `L2` Checklist

- [ ] standard note complete (~3-5 KB)
- [ ] 3-5 Semantic Memories
- [ ] 1-2 Episodic Memories
- [ ] 1 candidate Procedural Memory
- [ ] each memory has an `action` field
- [ ] links to old knowledge are described (`standalone` allowed)
- [ ] recommendation given for whether a memory should become core

### `L3` Checklist

- [ ] all `L2` requirements satisfied
- [ ] resident vs retrieval memory split completed
- [ ] at least one prior knowledge group revised or evaluated
- [ ] at least 2-3 procedural rules distilled
- [ ] conflicts, time evolution, or deprecated knowledge marked
- [ ] answer: "How does this paper change my knowledge structure?"

---

## Execution Flow

```text
1. Literature source
   - ArXiv / conference / peer recommendation
   ↓
2. L1 quick triage (5 minutes per paper)
   - assign P0 / P1 / P2
   - mark potential_memory: true / false
   ↓
3. L2 standard reading (45 minutes per paper, P1 papers)
   - generate the standard note
   - extract 5-8 long-term memories
   - output add / merge / update / contradict / deprecate suggestions
   ↓
4. High-value identification
   - decide whether to upgrade to L3
   - decide whether the memory should enter resident memory blocks
   ↓
5. L3 deep reading (2.5 hours per paper, P0 papers)
   - deepen method understanding
   - revise old knowledge
   - distill procedural rules
   - complete the knowledge upgrade
   ↓
6. Weekly consolidation (60-90 minutes, Sunday)
   - merge, compress, update, deprecate
```

---

**Strategy Author**: Scholar Agent  
**Approver**: Shengjie  
**Effective Date**: 2026-03-07  
**Version**: v2.1
