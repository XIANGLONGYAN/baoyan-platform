# SingleUnit Workflow

Research a single higher education organizational unit across 7 dimensions and produce a complete profile.

---

## Depth Modes

| Mode | Phases | Time Estimate | Use When |
|------|--------|---------------|----------|
| **Quick** | 1, 4, 6 | 2-5 min | Rapid overview, initial screening |
| **Standard** | 1, 2, 4, 5, 6 | 10-20 min | Default. Balanced depth and speed |
| **Deep** | All (1-6) | 20-40 min | Comprehensive. Includes document harvest |

Default depth is **standard** unless the user specifies otherwise.

---

## Phase 1: Discovery

**Goal:** Identify the unit, institution, website, and director.

**Steps:**

1. Confirm the unit name and institution with the user if ambiguous
2. Search for the unit's official website using QueryTemplates Section 1
3. Identify the unit director from the website or news search
4. Determine the institution's domain for site-specific queries later
5. Record the institution's Carnegie classification (from HigherEdContext.md reference)

**Output:** A discovery record with:
- Confirmed unit name
- Institution name and domain
- Unit website URL
- Director name and title (if found)
- Carnegie classification

**Quick mode:** If depth is "quick," skip to Phase 4 after discovery.

---

## Phase 2: Dimension Research

**Goal:** Research all 7 dimensions in parallel using dedicated agents per dimension.

**Platform-Aware Agent Dispatch:**

### Tier 1: Full PAI (PAI skills detected)

Launch 7 researcher agents in parallel, one per dimension:

```
Task({
  subagent_type: "researcher",
  description: "Charter/Mission research for {UNIT_NAME} [researcher-1]",
  prompt: "Research the charter and mission of {UNIT_NAME} at {INSTITUTION}.
    Use these queries from QueryTemplates.md Section 2:
    [insert parameterized queries]
    Populate these fields from UnitProfileSchema.md Dimension 1:
    founding_year, founding_mandate, current_mission, mission_evolution,
    strategic_alignment, authorizing_body.
    Return findings with source URLs for each field."
})
```

Repeat for all 7 dimensions:
1. Charter/Mission (QueryTemplates Section 2)
2. Leadership (QueryTemplates Section 3)
3. Organizational Position (QueryTemplates Section 4)
4. Services & Programs (QueryTemplates Section 5)
5. Key Artifacts (QueryTemplates Section 6)
6. Staffing & Scale (QueryTemplates Section 7)
7. External Recognition (QueryTemplates Section 8)

### Tier 2: Partial PAI (some researchers available)

Use available researcher agents for as many dimensions as possible. For remaining dimensions, use Task tool with general-purpose subagent_type and WebSearch/WebFetch.

### Tier 3: Bare Claude Code (no PAI)

Research dimensions sequentially using WebSearch and WebFetch directly. Use QueryTemplates as search query guides. This is slower but produces the same output.

**Dimension Agent Prompt Pattern:**

Each dimension agent receives:
- The unit name, institution, and website URL from Phase 1
- The specific query templates for their dimension (from QueryTemplates.md)
- The schema fields they must populate (from UnitProfileSchema.md)
- Instructions to return structured findings with source URLs per field
- The UnitResearchLens.md anti-hallucination rules

**Output:** 7 dimension reports, each containing field values and source URLs.

---

## Phase 3: Document Harvest (Deep Depth Only)

**Goal:** Collect PDFs, annual reports, and other documents for deeper analysis.

**Steps:**

1. From Phase 2 findings, identify URLs to:
   - Annual reports (PDF)
   - Strategic plans
   - Board/governance documents mentioning the unit
   - Research publications by the unit
2. Use Browser skill (if available) or WebFetch to retrieve document content
3. Extract relevant information and integrate into dimension findings
4. If PaperProcessor skill is available, use it for academic publications

**Skip this phase** for quick and standard depth modes.

---

## Phase 4: Synthesis

**Goal:** Merge findings from all agents into a coherent profile.

**Steps:**

1. **Collect all dimension reports** from Phase 2 (or Phase 1 findings if quick mode)
2. **Deduplicate** - Remove duplicate information found by multiple agents
3. **Resolve conflicts** - Apply UnitResearchLens.md conflict resolution rules
4. **Calculate confidence scores** per dimension and overall, per UnitResearchLens.md
5. **Identify patterns** - Look for cross-dimensional insights (org position vs mission alignment, staffing vs service scope)
6. **Flag gaps** - List all fields that could not be populated
7. **Write executive summary** - Synthesize the most important findings into 2-3 sentences

**Output:** A merged, validated dataset ready for template population.

---

## Phase 5: QA Verification (Standard and Deep Only)

**Goal:** Fact-check the profile against sources.

**Steps:**

1. Verify the director name and title are current (check multiple recent sources)
2. Verify the unit website URL is live and correct
3. Spot-check 3-5 specific claims against their cited sources
4. Verify any statistics or numbers against their sources
5. Check that no fields contain fabricated information (compare against UnitResearchLens.md guardrails)

**If QA Fact Checker agent is available (PAI):** Dispatch it with the draft profile and source list.
**If not available:** Perform verification checks manually using WebFetch on cited URLs.

**Output:** QA report noting any corrections needed. Apply corrections before proceeding.

---

## Phase 6: Report Generation

**Goal:** Produce the final profile document.

**Steps:**

1. Read `UnitProfileTemplate.md`
2. Populate every section with synthesized findings
3. For each section, include the `Sources:` line with URLs consulted
4. Fill the Research Notes section with completeness score, gaps, and data quality notes
5. If a LeaderProfile was requested or the director has substantial public presence, also fill `LeaderProfileTemplate.md`

**Output:** Completed UnitProfile markdown document(s).

**Save location:** User-specified output directory, or default to current working directory.

---

## Error Handling

| Issue | Resolution |
|-------|-----------|
| Unit not found / ambiguous | Ask user to clarify. Provide candidates if partial matches found. |
| Website is down or inaccessible | Note in gaps. Use cached/archived versions if available. Research from external sources only. |
| Director cannot be identified | Mark as "Not identified in available sources." Do not guess. |
| Agent times out | Use available results. Note which dimensions are incomplete. |
| Conflicting information | Apply UnitResearchLens.md conflict rules. Note conflicts in researcher_notes. |

---

## Example Invocation

**User says:** "Quick profile of the Office of Digital Learning at Georgia Tech"

**Workflow execution:**
1. Phase 1: Discover unit website (cdl.gatech.edu likely), identify director, confirm Carnegie R1
2. Phase 4: Synthesize discovery findings into profile fields
3. Phase 6: Generate UnitProfile from available data

**User says:** "Deep dive on EDUCAUSE member centers for teaching and learning at Big Ten universities"

**This triggers MultiUnit workflow instead** (see MultiUnit.md). SingleUnit is called by MultiUnit for each identified unit.
