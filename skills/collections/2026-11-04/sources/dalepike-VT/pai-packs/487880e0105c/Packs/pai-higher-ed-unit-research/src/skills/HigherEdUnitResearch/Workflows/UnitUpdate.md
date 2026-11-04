# UnitUpdate Workflow

Refresh an existing unit profile by identifying stale sections and re-researching targeted dimensions.

---

## When to Use

- A profile was created months ago and may have outdated leadership or program information
- The user knows something has changed (e.g., "they have a new director") and wants a targeted update
- A periodic refresh of profiles in a tracked portfolio

---

## Phase 1: Load Existing Profile

**Steps:**

1. Read the existing UnitProfile markdown file
2. Extract the `research_date` from the profile metadata
3. Calculate the age of the profile in days
4. Identify the depth level used in the original research

**If no existing profile is found:** Redirect to SingleUnit workflow instead.

---

## Phase 2: Staleness Assessment

**Determine which dimensions need refreshing:**

| Dimension | Staleness Threshold | Rationale |
|-----------|-------------------|-----------|
| Leadership | 90 days | Directors change. Most time-sensitive. |
| Services & Programs | 180 days | Programs evolve semester-to-semester |
| Key Artifacts | 180 days | New reports, publications may exist |
| External Recognition | 365 days | Awards and conferences are annual cycles |
| Charter/Mission | 365 days | Rarely changes, but reorgs happen |
| Org Position | 365 days | Restructuring is infrequent but impactful |
| Staffing & Scale | 365 days | Budget cycles are annual |

**Priority refresh targets:**
1. Any dimension the user specifically flagged
2. Leadership (always check if profile is 90+ days old)
3. Dimensions with confidence scores below 0.5 in the original profile
4. Dimensions past their staleness threshold

---

## Phase 3: Targeted Re-Research

**For each dimension flagged for refresh:**

1. Use the original profile's source URLs to check for updates at the same sources
2. Run fresh QueryTemplates queries for the dimension
3. Compare new findings against existing profile data
4. Note what has changed, what is confirmed, and what is newly discovered

**Agent dispatch follows the same tier pattern as SingleUnit:**
- Tier 1 (Full PAI): Launch researcher agents per dimension
- Tier 2 (Partial PAI): Use available researchers
- Tier 3 (Bare Claude Code): Research sequentially with WebSearch/WebFetch

**Only research flagged dimensions.** Do not re-research dimensions that are within their freshness threshold unless the user requests it.

---

## Phase 4: Merge Updates

**Steps:**

1. For each refreshed dimension, compare new findings to existing profile:
   - **Confirmed:** Data matches. Update `research_date` for the section.
   - **Updated:** Data has changed. Replace old data with new. Note the change.
   - **New:** Additional information found that was not in the original. Add it.
   - **Removed:** Something previously present is no longer found. Investigate before removing. It may have moved, not disappeared.

2. Update profile metadata:
   - Set new `research_date` to today
   - Recalculate confidence scores for refreshed dimensions
   - Recalculate overall confidence
   - Update `sources_consulted` with new URLs
   - Add a note to `researcher_notes` about what was refreshed and why

3. Preserve the original profile's non-refreshed dimensions exactly as they were

---

## Phase 5: Change Report

**Present a summary of changes to the user before saving:**

```markdown
## Update Summary: {UNIT_NAME}

**Original Profile Date:** {original_date}
**Updated:** {today}
**Dimensions Refreshed:** {list}

### Changes Detected

| Dimension | Field | Old Value | New Value |
|-----------|-------|-----------|-----------|
| Leadership | director_name | Jane Smith | John Doe |
| Services | flagship_programs | [added] | "New AI Fellows Program" |
| ... | ... | ... | ... |

### Confirmed (No Changes)

{List dimensions checked where no changes were found}

### Not Refreshed

{List dimensions that were within freshness threshold and not re-researched}
```

**Save the updated profile only after user confirms the changes look correct.**

---

## Error Handling

| Issue | Resolution |
|-------|-----------|
| Original profile file not found | Ask user for the file path. If truly missing, redirect to SingleUnit. |
| Original profile has no research_date | Treat all dimensions as stale. Effectively a full refresh. |
| Source URLs from original profile are dead | Note dead links. Use fresh queries to find current sources. |
| Conflicting information between old and new | Apply UnitResearchLens.md conflict rules. Prefer more recent, higher-tier sources. |
