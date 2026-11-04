# Query Templates

Parameterized search queries organized by research dimension. Agents should substitute `{UNIT_NAME}`, `{INSTITUTION}`, and `{DIRECTOR_NAME}` with actual values before executing.

These queries are starting points. Agents should follow promising leads and adapt queries based on initial findings.

---

## Section 0: Function-Based Discovery

**Use this section FIRST when the user asks about a broad function (e.g., "digital learning" or "AI centers") rather than a specific named unit.** The goal is to identify which unit(s) at an institution perform the requested function, since names vary wildly across institutions. See HigherEdContext.md "Digital Learning Innovation Function Map" for the full name variant list.

### Step 1: Broad Function Sweep

Run multiple queries using name variants for the target function. For digital learning innovation, run ALL of these:

```
site:{INSTITUTION_DOMAIN} "teaching and learning" OR "digital learning" OR "academic innovation" OR "instructional" center OR office
```
```
site:{INSTITUTION_DOMAIN} "online learning" OR "eLearning" OR "educational technology" OR "learning design"
```
```
"{INSTITUTION}" "center for teaching" OR "center for academic innovation" OR "learning innovation" OR "digital education"
```
```
"{INSTITUTION}" provost "digital" OR "teaching" OR "innovation" OR "online" OR "learning design"
```

### Step 2: Org Chart Identification

```
site:{INSTITUTION_DOMAIN} organizational chart OR "org chart" provost OR "academic affairs"
```
```
"{INSTITUTION}" provost "reporting units" OR "our team" OR "leadership"
```

### Step 3: Confirm Unit Identity

Once candidate unit(s) are identified, verify with:
```
site:{INSTITUTION_DOMAIN} "{CANDIDATE_UNIT_NAME}" about OR mission OR team
```

**If multiple units share the function:** Note the distribution pattern (see UnitResearchLens.md "Distributed Function Patterns") and profile the primary unit while documenting the others.

---

## Section 1: Unit Discovery

Use these when you know criteria but need to identify specific units.

```
"{CRITERIA}" site:edu
```
```
EDUCAUSE "{CRITERIA}" member profile
```
```
"{CRITERIA}" higher education "center for" OR "office of" OR "institute for"
```
```
"{CRITERIA}" university announcement launch established
```
```
site:linkedin.com/company "{CRITERIA}" university .edu
```

---

## Section 2: Charter and Mission

```
"{UNIT_NAME}" "{INSTITUTION}" mission OR "about us" OR "who we are"
```
```
"{UNIT_NAME}" "{INSTITUTION}" founded OR established OR created OR launched
```
```
"{INSTITUTION}" board OR trustees OR regents "{UNIT_NAME}" approved OR established
```
```
"{UNIT_NAME}" "{INSTITUTION}" strategic plan OR vision OR goals
```
```
site:{INSTITUTION_DOMAIN} "{UNIT_NAME}" history OR timeline OR milestones
```

---

## Section 3: Leadership

```
"{UNIT_NAME}" "{INSTITUTION}" director OR "executive director" OR "vice provost" OR dean
```
```
site:linkedin.com "{UNIT_NAME}" "{INSTITUTION}" director
```
```
"{DIRECTOR_NAME}" "{INSTITUTION}" biography OR profile OR CV
```
```
"{DIRECTOR_NAME}" keynote OR presentation OR panel OR conference
```
```
"{DIRECTOR_NAME}" "{INSTITUTION}" appointed OR named OR hired
```

---

## Section 4: Organizational Position

```
"{INSTITUTION}" organizational chart OR org chart "{UNIT_NAME}"
```
```
"{INSTITUTION}" provost OR "vice president" "{UNIT_NAME}" reports
```
```
"{INSTITUTION}" "{UNIT_NAME}" division OR department OR college
```
```
site:{INSTITUTION_DOMAIN} "reports to" OR "reporting to" "{UNIT_NAME}"
```

---

## Section 5: Services and Programs

```
"{UNIT_NAME}" "{INSTITUTION}" services OR programs OR offerings
```
```
"{UNIT_NAME}" "{INSTITUTION}" workshop OR training OR consultation OR support
```
```
"{UNIT_NAME}" "{INSTITUTION}" faculty OR students OR staff development
```
```
site:{INSTITUTION_DOMAIN}/{UNIT_PATH} programs OR services OR initiatives
```
```
"{UNIT_NAME}" "{INSTITUTION}" annual report OR year in review
```

---

## Section 6: Key Artifacts

```
site:{INSTITUTION_DOMAIN} "{UNIT_NAME}" report OR framework OR toolkit OR guide
```
```
"{UNIT_NAME}" "{INSTITUTION}" annual report filetype:pdf
```
```
"{UNIT_NAME}" "{INSTITUTION}" newsletter OR blog OR news
```
```
"{UNIT_NAME}" "{INSTITUTION}" twitter OR linkedin OR social media
```
```
"{UNIT_NAME}" "{INSTITUTION}" white paper OR publication OR research
```

---

## Section 7: Staffing and Scale

```
site:linkedin.com/in "{UNIT_NAME}" "{INSTITUTION}"
```
```
"{UNIT_NAME}" "{INSTITUTION}" staff OR team OR "meet our" OR directory
```
```
site:higheredjobs.com "{UNIT_NAME}" "{INSTITUTION}"
```
```
"{INSTITUTION}" budget "{UNIT_NAME}" OR "{DIVISION_NAME}"
```
```
"{INSTITUTION}" "{UNIT_NAME}" "full-time" OR FTE OR positions
```

---

## Section 8: External Recognition

```
"{UNIT_NAME}" "{INSTITUTION}" award OR recognition OR honor OR "best practice"
```
```
"{UNIT_NAME}" "{INSTITUTION}" EDUCAUSE OR OLC OR AAC&U OR APLU
```
```
"{UNIT_NAME}" "{INSTITUTION}" partnership OR collaboration OR consortium
```
```
"{UNIT_NAME}" "{INSTITUTION}" "Chronicle of Higher Education" OR "Inside Higher Ed"
```
```
"{DIRECTOR_NAME}" OR "{UNIT_NAME}" keynote OR plenary OR invited speaker
```

---

## Section 9: Multi-Unit Discovery

Use these when researching a category of units across multiple institutions.

**Important:** When searching for a functional category (like "digital learning"), you must search across multiple name variants. Institutions use different names for the same function. See HigherEdContext.md "Name Variant Quick Reference" for the full list.

### Standard Multi-Unit Queries

```
"{UNIT_TYPE}" R1 university OR "research university" site:edu
```
```
EDUCAUSE "{UNIT_TYPE}" program OR center OR office
```
```
"{UNIT_TYPE}" higher education "best practices" OR "case study" OR model
```
```
"{UNIT_TYPE}" university "annual report" OR "year in review" filetype:pdf
```
```
"{UNIT_TYPE}" higher education directory OR listing OR members
```
```
"center for {TOPIC}" OR "office of {TOPIC}" OR "institute for {TOPIC}" university
```

### Function-Based Multi-Unit Queries

When the search criteria describes a function rather than a unit name, expand the search across name variants. Example for "digital learning innovation":

```
"center for academic innovation" OR "learning innovation" OR "digital learning" university
```
```
"center for teaching and learning" OR "center for teaching excellence" R1 university
```
```
"educational innovation" OR "learning design and innovation" OR "learning transformation" university
```
```
EDUCAUSE "academic innovation" OR "digital learning" OR "learning innovation" award OR recognition
```
```
"digital learning" OR "online learning" OR "academic innovation" university "annual report" filetype:pdf
```

### Association and Directory Queries

Professional associations maintain member lists that are excellent for discovery:

```
site:educause.edu "member" OR "profile" "{FUNCTION_KEYWORD}"
```
```
site:onlinelearningconsortium.org "{FUNCTION_KEYWORD}" member OR award
```
```
UPCEA "{FUNCTION_KEYWORD}" award OR innovation OR member
```
```
"POD Network" OR "Professional and Organizational Development" "{FUNCTION_KEYWORD}"
```

---

## Query Adaptation Notes

- **Domain-specific searches** (`site:{INSTITUTION_DOMAIN}`) are most reliable but require knowing the domain first. Use general queries to discover the domain, then switch to site-specific queries.
- **LinkedIn queries** are useful for staff discovery but results are often gated. Use the count of results as a proxy even if individual profiles are not accessible.
- **PDF searches** (`filetype:pdf`) often surface annual reports and strategic plans that are not linked from the main website.
- **Date-restricted searches** help when looking for recent leadership changes or program launches. Add `after:YYYY-MM-DD` to queries.
- **Negative keywords** help filter noise. Add `-jobs -careers` when not looking for job postings.
