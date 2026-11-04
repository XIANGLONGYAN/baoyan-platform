# Case Studies — Two Real Papers Produced with This Workflow

This document summarises the two empirical economics papers that validated this
workflow during April-May 2026. Both papers were produced from topic-locking to
a v1 submission-ready Word document in a single working day each.

These are **summaries only** — the full paper content is the original author's
intellectual property and is not redistributed in this repo.

---

## Case 1 — Submarine cables × employment in Africa

**Topic format**: Replication and extension of a canonical paper using a public-data substitute for restricted geocodes.

**Anchor paper**: Hjort, J. and Poulsen, J. (2019). 'The arrival of fast internet and employment in Africa', *American Economic Review*, 109(3), pp. 1032-1079. Headline: +3.1 to +4.3 pp employment in connected African localities post-cable arrival.

**Critique paper**: Roodman, D. (2024). 'The arrival of fast internet and employment in Africa: comment', arXiv:2401.13694. Headline: under preferred geocoding and treatment-zone definition, the original effect collapses to ~1.2 pp.

**This paper's contribution**:
1. First long-horizon (10–14 year post-cable) test extending Afrobarometer through Round 9 (2022)
2. Public-data substitute (GADM admin1 centroids) for the restricted AidData cluster geocodes used in both prior studies
3. Cable-landing distance metric (sparser, more geographically meaningful) instead of fibre-line proximity

**Sample**: 99,395 individuals × 11 countries × 7 Afrobarometer rounds (2005-2022).

**Specification**: Two-way fixed-effects DID with country and country × round fixed effects, cluster-robust standard errors at admin1 level.

**Headline result**: Connected (within 400 km of cable landing) × Post-arrival = **+8.8 pp** (s.e. 1.9, p < 0.001).

**Robustness battery (8 checks)**: drop South Africa, gender splits (M = +9.5, F = +8.8), urban/rural splits (U = +6.6, R = +7.7), age band splits (≤35 = +8.0, >35 = +9.1), 300-permutation placebo (p < 0.001), COVID-19 interaction null. Fibre-line proximity specifications give mostly null estimates at admin1 resolution, consistent with Roodman's spatial-resolution concern.

**Public data sources used**:
- Afrobarometer Rounds 3-9 SPSS files (direct URL, no registration required — discovered via `sboysel/afrobarometer` R package)
- AfTerFibre 2020 GeoJSON (FAO catalogue)
- GADM v4.1 admin1 polygons (UC Davis)
- Submarine cable arrival dates hardcoded from Hjort & Poulsen Table A.I

**Pipeline runtime**: 6 R scripts, total ≈ 8 minutes wall-clock.

**Final document**: 7,105 words (excluding tables, figures, references, appendix), Harvard Manchester reference style, 4 figures, 2 tables, 2 appendices.

---

## Case 2 — Climate × GDP growth (DJO vs BHM specification comparison)

**Topic format**: Specification comparison on extended public data.

**Anchor paper 1**: Dell, M., Jones, B.F. and Olken, B.A. (2012). 'Temperature shocks and economic growth: evidence from the last half century', *American Economic Journal: Macroeconomics*, 4(3), pp. 66-95. Headline: 1°C raises growth by -1.1 pp in poor countries (linear-with-income-interaction specification).

**Anchor paper 2**: Burke, M., Hsiang, S.M. and Miguel, E. (2015). 'Global non-linear effect of temperature on economic production', *Nature*, 527, pp. 235-239. Headline: productivity peaks at ~13°C; quadratic specification with no income interaction.

**This paper's contribution**: First long-horizon (1961-2024) public-data evaluation of the DJO–BHM debate. Estimates both specifications on a common sample and compares performance.

**Sample**: 6,711 country-year observations × 186 countries × 64 years (1961-2024).

**Specifications**:
- DJO linear: country FE + region × year FE, with `Temp × Poor` interaction
- BHM quadratic: country FE + country-specific quadratic time trends + year FE, quadratic in temperature

**Headline results**:
- DJO linear: `Temp × Poor` coefficient is statistically indistinguishable from zero in all three sample windows (1961-2003, 1961-2024, 2004-2024); point estimates in the wrong sign relative to DJO 2012
- BHM quadratic: linear coefficient β₁ = +0.129 (p = 0.034), quadratic β₂ = -0.003 (p = 0.091); productivity-maximising temperature T* = 18.8 °C in full sample (vs 17.7 °C in DJO sample window only)
- 1.1 °C drift in T* is directionally consistent with observed warming, but interpreted cautiously
- High-income subsample yields T* = 14.0 °C, within one degree of BHM's reported 13 °C

**Robustness battery (12 checks)**: drop oil exporters, drop small islands, balanced panel, alternative time-trend structures, region × year FE, four income subsamples, time sub-windows, precip lag.

**Public data sources used**:
- World Bank WDI via R `WDI` package (217 economies, 1960-2024)
- CRU TS v4.09 country aggregates from University of East Anglia (292 territories, 1901-2024)

**Pipeline runtime**: 6 R scripts, total ≈ 6 minutes wall-clock.

**Final document**: 2,960 words (within 3,000-word course limit, excluding tables/figures/references/appendix), Harvard Manchester reference style, 4 figures, 2 tables, 1 appendix.

---

## Pattern observations across the two cases

**What worked well**:
1. Public-direct-link strategy bypassed institutional registration in both cases
2. Anchor paper PDFs extracted via `pdftotext` provided the concrete tables (cable arrival dates, country sample lists) needed for hardcoding
3. The 6-script R pipeline was reused with minimal modification across two very different empirical settings
4. Markdown → Pandoc → Word with embedded tables and figures kept formatting consistent across versions

**What needed adapting**:
1. Different identification strategies (DID vs panel-FE vs quadratic) require different `fixest::feols` formulae but the surrounding scaffolding is identical
2. Different climate / geographic data require different unit conversions (lwgeom vs planar; °C vs degrees)
3. Word-count adaptation differed: Case 1 needed expansion (6,150 → 7,105), Case 2 needed contraction (3,346 → 2,960)
4. Reference style was Harvard Manchester in both cases (UoM default), but APA 7 / AER traditional are equally supported

**Common failure modes avoided**:
1. **Specification searching**: both papers explicitly chose the preferred specification by ex-ante criterion (sample-median threshold, near-canonical functional form), not by maximum |t|
2. **Causal overclaiming**: both abstracts and discussion sections were tightened in iteration to use measured language ("is associated with", "is estimated to be", "directionally consistent with")
3. **Caption-image mismatch**: detected and corrected before submission
4. **Reference verification**: every reference cross-checked via WebSearch for DOI / pages / journal volume
