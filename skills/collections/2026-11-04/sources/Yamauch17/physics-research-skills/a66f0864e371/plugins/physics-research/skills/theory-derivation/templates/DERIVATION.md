# DERIVATION — <problem>

<!-- Default template. Use a repository-specified derivation location or format when one exists. -->

> Stage 2 of production-mode. A referee must be able to check this line by line.
> Every symbol below is cited by the code (see convention-driven-coding).

## 1. Conventions (pin these BEFORE deriving)
<!-- If the repository designates another convention record for this calculation, cite it here and
omit duplicate rows. Otherwise fill the default table below. -->
| # | Convention | Choice |
|---|-----------|--------|
| C1 | Transform / Fourier sign | e^{...} |
| C2 | Sign / metric | ... |
| C3 | Index / component order | ... |
| C4 | Units / what = 1 | ... |
| C5 | Reference / zero point | ... |
| C6 | Normalization | ... |
<!-- Add domain-specific rows, e.g. a gauge choice or a curvature-sign convention. -->

## 2. Derivation (every step, no jumps)
### Step 1 — <name>
<full algebra>
**Independent check:** <random-input spot-check with counter-candidate, hand proof, known limit, or symbolic check> → [PASS]

### Step 2 — <name>
...

## 3. Result
- Final model (numbered):
$$
\dots
\tag{1}
$$
- Symmetries: <list, each verified by an applicable analytic or numerical check>
- Effective / reduced model + **validity range**: ...

## 4. Verification plan (feeds Stage 5, physical-verification)
For each item, identify the evidence or give a concrete `N/A` applicability reason:
① units · ② symmetries to apply · ③ known limit to reduce to (benchmark from `REFERENCES.md` or the repository-specified reference record) ·
④ convergence knobs when discretization/truncation exists · ⑤ self-consistency identity.
