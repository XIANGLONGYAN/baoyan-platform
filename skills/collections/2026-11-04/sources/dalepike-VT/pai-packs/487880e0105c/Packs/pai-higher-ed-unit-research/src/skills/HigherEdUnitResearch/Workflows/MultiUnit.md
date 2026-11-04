# MultiUnit Workflow

Discover and research multiple higher education units matching given criteria, then produce individual profiles and a comparative analysis.

---

## Phase 1: Criteria Definition

**Goal:** Confirm research scope with the user before proceeding.

**Collect:**

| Parameter | Description | Example |
|-----------|-------------|---------|
| `unit_type` | What kind of unit to research | "AI centers," "teaching and learning centers," "digital learning offices" |
| `institution_criteria` | Which institutions to search | "R1 universities," "Big Ten schools," "top 20 public universities" |
| `count` | How many units to profile | 5, 10, 15 (default: 10) |
| `depth` | Research depth per unit | quick, standard, deep (default: standard) |
| `geographic_scope` | Region filter if applicable | US only, global, specific states |
| `additional_filters` | Any other constraints | "established after 2020," "reports to Provost" |

**Present the confirmed scope to the user for approval before proceeding.**

Example confirmation:
> I'll research up to 10 AI centers/institutes at R1 universities in the US, using standard depth. I'll present the candidate list for your review before researching each one. Proceed?

---

## Phase 2: Unit Discovery

**Goal:** Identify N units matching the criteria.

**Steps:**

1. Use QueryTemplates Section 9 (Multi-Unit Discovery) with substituted parameters
2. Search EDUCAUSE member directories, professional association listings, and institutional websites
3. Cross-reference with known lists (e.g., EDUCAUSE Top 10, APLU Innovation Alliance members)
4. Build a candidate list with:
   - Unit name
   - Institution name
   - Website URL (if found quickly)
   - Brief description (1 sentence)
   - How it was found (source)

5. **Present the candidate list to the user for approval**
   - Show all candidates found (may exceed requested count)
   - Let user select which to include, exclude, or add
   - Confirm final list before proceeding

**Important:** Do not proceed to Phase 3 until the user approves the list. Discovery may surface unexpected or irrelevant results.

---

## Phase 3: Parallel SingleUnit Research

**Goal:** Research each approved unit using the SingleUnit workflow.

**Platform-Aware Dispatch:**

### Tier 1: Full PAI

Launch N SingleUnit workflows as parallel Task agents:

```
// For each unit in approved list:
Task({
  subagent_type: "general-purpose",
  description: "SingleUnit research: {UNIT_NAME} at {INSTITUTION} [unit-researcher-{N}]",
  prompt: "You are researching a higher education organizational unit.
    Read and follow the SingleUnit workflow at src/Workflows/SingleUnit.md.

    Unit: {UNIT_NAME}
    Institution: {INSTITUTION}
    Website: {WEBSITE_URL}
    Depth: {DEPTH}

    Reference files to read:
    - UnitProfileSchema.md (data model)
    - QueryTemplates.md (search queries)
    - UnitResearchLens.md (synthesis rules)
    - UnitProfileTemplate.md (output format)

    Return the completed UnitProfile markdown document.",
  run_in_background: true
})
```

All N agents run simultaneously. Monitor for completion.

### Tier 2: Partial PAI

Launch agents for as many units as practical. If researcher agents are limited, batch units into groups of 3-5.

### Tier 3: Bare Claude Code

Research units sequentially using SingleUnit workflow. Inform the user this will take longer. Consider reducing depth to "quick" if more than 5 units.

**Output:** N completed UnitProfile documents.

---

## Phase 4: Comparative Analysis

**Goal:** Identify patterns, differences, and standout units across all profiles.

**Steps:**

1. Read all completed UnitProfiles from Phase 3
2. For each analysis section in ComparativeReportTemplate.md:
   - **Organizational Models** - Tabulate reporting lines and unit types
   - **Scale and Resourcing** - Compare staffing and budget estimates (note confidence levels)
   - **Mission Differentiation** - Map missions on a specialist-to-generalist spectrum
   - **Program Patterns** - Identify universal, common, and distinctive services
   - **Leadership Profiles** - Compare titles, backgrounds, tenure
   - **Standout Units** - Identify top performers in 4 categories (authority, scale, innovation, visibility)
3. Apply UnitResearchLens.md comparative analysis guidance
4. Write executive summary synthesizing the most important cross-cutting findings
5. Document all gaps and caveats honestly

**Output:** Completed ComparativeReport markdown document.

---

## Phase 5: Final Report Package

**Goal:** Deliver the complete research package to the user.

**Deliverables:**

1. **ComparativeReport** - The cross-unit analysis (ComparativeReportTemplate.md)
2. **Individual UnitProfiles** - One per unit researched (UnitProfileTemplate.md)
3. **LeaderProfiles** - For directors with substantial public presence (LeaderProfileTemplate.md) (optional, deep depth only)
4. **ResearchBrief** - Executive summary for sharing (ResearchBriefTemplate.md) (optional, generated on request)

**Save Structure:**

```
{output_directory}/
  comparative-report.md
  profiles/
    {institution-slug}-{unit-slug}.md
    {institution-slug}-{unit-slug}.md
    ...
  leaders/          (deep depth only)
    {director-name-slug}.md
    ...
  research-brief.md (if requested)
```

**Offer to generate the ResearchBrief** if the user might want to share findings with others:
> Would you like me to generate a shareable Research Brief? This is a clean executive summary without research metadata, suitable for forwarding to colleagues.

---

## Error Handling

| Issue | Resolution |
|-------|-----------|
| Fewer units found than requested | Report what was found. Suggest broadening criteria. |
| Some unit profiles fail or time out | Complete the report with available profiles. Note which failed. |
| Units are too dissimilar to compare | Note this in the comparative report. Group into subcategories if possible. |
| User rejects discovery list | Refine search criteria and re-run Phase 2. |
| Rate limiting on web searches | Reduce parallelism. Space out requests. Use cached results where possible. |

---

## Example Invocations

**"Research AI centers at R1 universities"**
- Criteria: unit_type=AI centers, institution_criteria=R1, count=10, depth=standard
- Discovery phase searches for "artificial intelligence" + "center" OR "institute" at R1 schools

**"Compare teaching and learning centers at Big Ten schools, deep dive"**
- Criteria: unit_type=CTLs, institution_criteria=Big Ten (14 schools), count=14, depth=deep
- All 14 Big Ten institutions researched. Document harvest included.

**"Quick scan of digital learning offices at Virginia's public universities"**
- Criteria: unit_type=digital learning, institution_criteria=Virginia public, depth=quick
- Fast overview mode. No agent parallelism needed for ~15 schools at quick depth.
