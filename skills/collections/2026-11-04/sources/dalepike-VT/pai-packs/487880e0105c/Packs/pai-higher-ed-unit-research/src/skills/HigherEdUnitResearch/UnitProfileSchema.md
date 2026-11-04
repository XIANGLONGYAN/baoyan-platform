# Unit Profile Schema

Defines the 7 research dimensions and their fields for profiling a higher education organizational unit. Every unit profile must attempt to populate all 7 dimensions. Missing data is recorded as gaps, never fabricated.

---

## Dimension 1: Charter and Mission

The founding context and current purpose of the unit.

| Field | Type | Description |
|-------|------|-------------|
| `founding_year` | Year or "Unknown" | When the unit was established |
| `founding_mandate` | Text | Original charge or reason for creation |
| `current_mission` | Text | Current mission statement (verbatim if published) |
| `mission_evolution` | Text | How the mission has changed since founding (if applicable) |
| `strategic_alignment` | Text | How the unit aligns with the institution's strategic plan |
| `authorizing_body` | Text | Who approved the unit's creation (Board, Provost, etc.) |

---

## Dimension 2: Leadership

Current leadership and governance of the unit.

| Field | Type | Description |
|-------|------|-------------|
| `director_name` | Text | Name of the unit director/head |
| `director_title` | Text | Official title |
| `director_start_date` | Date or "Unknown" | When they assumed the role |
| `reports_to` | Text | Direct supervisor (name and title) |
| `governance_bodies` | List | Advisory boards, steering committees, etc. |
| `leadership_team` | List | Other named leaders (associate directors, etc.) |
| `director_background` | Text | Brief professional background (see LeaderProfileTemplate) |

---

## Dimension 3: Organizational Position

Where the unit sits in the institutional hierarchy and how it relates to peer units.

| Field | Type | Description |
|-------|------|-------------|
| `institution_name` | Text | Full institution name |
| `institution_type` | Text | Carnegie classification or international equivalent |
| `reporting_division` | Text | The division/VP area the unit reports to |
| `org_level` | Text | Center, Institute, Office, Division, Program, etc. |
| `peer_units` | List | Other units at the same institution that overlap or collaborate |
| `dotted_line_relationships` | List | Informal or secondary reporting relationships |
| `org_chart_url` | URL | Link to published org chart (if found) |

---

## Dimension 4: Services and Programs

What the unit actually does.

| Field | Type | Description |
|-------|------|-------------|
| `service_categories` | List | High-level service areas (e.g., "Faculty Development," "Course Design") |
| `flagship_programs` | List | Named programs or initiatives the unit is known for |
| `audiences` | List | Primary constituencies (faculty, students, staff, leadership) |
| `delivery_modes` | List | How services are delivered (workshops, consultations, online, embedded) |
| `signature_events` | List | Annual conferences, symposia, or recurring events hosted |
| `tools_and_platforms` | List | Technology platforms managed or supported by the unit |

---

## Dimension 5: Key Artifacts

Published materials and digital presence.

| Field | Type | Description |
|-------|------|-------------|
| `website_url` | URL | Primary unit website |
| `annual_reports` | List[URL] | Links to annual reports (if published) |
| `strategic_plans` | List[URL] | Links to unit-level strategic plans |
| `frameworks` | List | Frameworks, models, or toolkits published by the unit |
| `notable_publications` | List | Reports, white papers, or research published by the unit |
| `social_media` | List[URL] | Active social media profiles |
| `newsletters` | Text | Newsletter or regular communications (if any) |

---

## Dimension 6: Staffing and Scale

The unit's resources and operational footprint. All estimates must include confidence scores.

| Field | Type | Description |
|-------|------|-------------|
| `staff_fte_estimate` | Number | Estimated full-time equivalent staff |
| `staff_fte_confidence` | 0.0-1.0 | Confidence in staff estimate (see HigherEdContext.md) |
| `staff_fte_source` | Text | How the estimate was derived |
| `budget_estimate` | Text | Estimated annual budget (range acceptable) |
| `budget_confidence` | 0.0-1.0 | Confidence in budget estimate |
| `budget_source` | Text | How the estimate was derived |
| `physical_space` | Text | Dedicated facilities (if known) |
| `growth_trajectory` | Text | Growing, stable, contracting (with evidence) |

---

## Dimension 7: External Recognition

The unit's reputation and visibility beyond its institution.

| Field | Type | Description |
|-------|------|-------------|
| `awards` | List | Awards or recognitions received |
| `partnerships` | List | Named external partnerships or consortia |
| `media_mentions` | List | Notable media coverage |
| `conference_presence` | List | Major conferences where the unit presents regularly |
| `peer_citations` | List | Instances of other institutions citing this unit as a model |
| `national_roles` | List | Leadership roles in professional associations |

---

## Maturity Signals (Optional Assessment)

After completing a profile, the researcher may assign a lightweight maturity signal based on observable evidence. This is not a formal rating. It is a heuristic based on the Designed Change Transformation Readiness framework's five-level scale, applied as a soft lens to help readers quickly calibrate what they're looking at.

**This assessment is based only on externally observable evidence. Do not infer maturity from absence of evidence.**

### Maturity Levels

| Level | Label | Observable Signals |
|-------|-------|-------------------|
| 1 | **Pre-formation** | No dedicated unit. Functions performed ad hoc by individuals or committees. No website, no named director. |
| 2 | **Emerging** | Unit recently formed or very small. Limited web presence. Few named programs. Mission may be vague or borrowed. Often grant-funded or initiative-stage. |
| 3 | **Developing** | Established unit with dedicated staff, clear mission, and defined services. May lack R&D function or external visibility. Relies on a single leader or single funding source. At the inflection point between operational and strategic. |
| 4 | **Established** | Integrated unit with multiple service lines, named programs, published reports, external partnerships, and evidence of cross-institutional collaboration. Governance structures visible. Staff includes diverse functional roles. |
| 5 | **Leading** | Sets standards for others. Active conference presence, awards, peer citations, published frameworks. Dual-function architecture (service + R&D) evident. Leadership has national visibility. Funding appears diversified. Unit's mission is understood beyond its own walls. |

### Five Assessment Dimensions

For each, note a quick signal based on available evidence:

| Dimension | What to Look For |
|-----------|-----------------|
| **Mission Clarity** | Is the mission published, specific, and connected to institutional strategy? Or vague/generic? |
| **Strategic Positioning** | Does the unit have clear partnerships and a defined scope? Or does it try to be everything? |
| **Innovation Architecture** | Does the unit run both reliable services AND exploratory/R&D work? Or just one? |
| **Talent & Capabilities** | Is the team cross-functional (design, tech, research, strategy)? Or single-function? |
| **Sustainability** | Does the unit have stable governance, diversified funding, and continuity beyond one leader? Or is it personality-driven? |

### How to Record

In the profile's Research Notes section, add:

```
### Maturity Signal: {LEVEL} - {LABEL}

Evidence: {1-3 sentences citing specific observable signals that support this level}
Dimensions: Mission ({signal}), Positioning ({signal}), Architecture ({signal}),
            Talent ({signal}), Sustainability ({signal})
```

### Rules

- **Do not assign a maturity signal at quick depth.** Not enough evidence.
- **This is a soft signal, not a score.** It helps readers calibrate, not rank.
- **Base only on evidence.** If you can't observe it, don't assess it. Note "Insufficient evidence" for dimensions you can't evaluate.
- **In comparative reports,** maturity signals enable powerful pattern analysis (e.g., "Most R1 AI centers are at Level 2-3, suggesting this is a nascent function"). But never present them as rankings.

---

## Profile Metadata

Every profile includes metadata about the research process itself.

| Field | Type | Description |
|-------|------|-------------|
| `research_date` | Date | When the research was conducted |
| `depth` | quick/standard/deep | Research depth used |
| `overall_confidence` | 0.0-1.0 | Overall confidence across all dimensions |
| `gaps_identified` | List | Dimensions or fields where data was not found |
| `sources_consulted` | List[URL] | All sources accessed during research |
| `researcher_notes` | Text | Observations about data availability, quality, or surprises |
| `maturity_signal` | 1-5 or "Not assessed" | Maturity level (standard/deep depth only) |
| `function_distribution` | Text | Consolidated / Split / Federated / Fragmented (see UnitResearchLens.md) |

---

## Completeness Scoring

After populating all dimensions, calculate a completeness score:

| Score | Meaning |
|-------|---------|
| **Complete** (90-100%) | All core fields populated with evidence |
| **Substantial** (70-89%) | Most fields populated, gaps in 1-2 dimensions |
| **Partial** (50-69%) | Major gaps in 3+ dimensions |
| **Skeletal** (below 50%) | Only basic identification and 1-2 dimensions |

**Note:** Completeness is about data availability, not unit quality. A skeletal profile of a secretive unit is valid; a fabricated "complete" profile is not.
