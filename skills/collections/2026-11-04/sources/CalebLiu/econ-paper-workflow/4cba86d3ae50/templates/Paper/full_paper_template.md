---
title: "<Your title here — concise, specific, signal the contribution>"
author: "<Anonymous for blind review / Your name>"
date: "<Month Year>"
abstract: |
  <200-300 words. Structure:
   (1) What does the literature say (anchor + critique in 1-2 sentences)
   (2) What's the open question this paper addresses
   (3) Data and method (1 sentence each)
   (4) Headline result with key number (in narrative form)
   (5) Robustness battery summary (1 sentence)
   (6) Interpretation / contribution to debate (1-2 sentences)>
keywords: keyword1, keyword2, keyword3, keyword4
---

# Introduction

<Hook: 1-2 sentences on the substantive question. Why does this matter now?>

<Anchor study: what does the canonical paper find? Critique: what does the recent revision argue? The two prior studies disagree about <X>.>

<Open question: 1-2 sentences on what neither prior study can answer.>

<This paper makes <N> contributions. First... Second... Third...>

<Empirically, the paper combines <method 1> with <method 2>... The baseline specification...>

<The findings are <striking / null / mixed>. <Headline number with brief context.> The result is robust to <list of robustness checks>.>

<The paper contributes... The conclusion is not that one specification is universally correct, but that...>

<The remainder of the paper proceeds as follows. Section 2 reviews related literature. Section 3 describes the data. Section 4 sets out the empirical strategy. Section 5 reports the results and robustness checks. Section 6 discusses interpretation, limitations, and implications for future research.>

# Related Literature

## <Stream 1: substantive area>

<2-3 paragraphs covering 4-6 key papers in the substantive area. Each citation should be more than just a name-drop — give the headline finding and how it relates to your paper.>

## <Stream 2: methodological frontier>

<1 paragraph on the recent econometric advances that inform your identification strategy. Cite Goodman-Bacon, Callaway-Sant'Anna, de Chaisemartin-D'Haultfoeuille, Sun-Abraham, etc., as appropriate.>

## Contribution

<1 paragraph stating the 3 contributions to the literature explicitly. Use parallel structure: "To literature 1, this paper contributes... To literature 2, this paper contributes... And to literature 3..."

# Data and Sample

## Country / unit sample

<Justify the sample selection. Explicitly state the inclusion/exclusion rules.>

## <Data source 1>

<Description, source URL, coverage, key variables.>

## <Data source 2>

<...>

## Country mapping / merging

<Describe the merge strategy. If using fuzzy matching, give the threshold and match rate.>

## Constructed analysis panel

<Final sample dimensions: N obs, N units, time period. Mention any pre-treatment balance check.>

# Empirical Strategy

## Baseline specification

<Write the equation in LaTeX. Define every term. State the parameter of interest.>

$$
Y_{it} = \alpha_i + \gamma_t + \beta \cdot D_{it} + X'_{it}\theta + \varepsilon_{it}, \quad (1)
$$

<Explain FE structure, what is absorbed, where identification comes from.>

## Identification assumptions

<Three subsections, one per assumption. State each, give a reason it is plausible, flag the most credible threat to each.>

## Robustness battery

<Brief paragraph listing the robustness checks performed. Detail comes in §5.5.>

# Results

## Sample and naive comparisons

<Set up the analysis with descriptive statistics and a naive 2×2 comparison if applicable.>

## Static estimates

<Discuss Table 1. State the headline number with confidence interval. Compare to anchor paper's headline.>

**Table 1.** <Title>

| Spec | β (SE) | Comparator (SE) | T* (°C) | N |
|:---|:---:|:---:|:---:|---:|
| 1961–2003 | 0.171** (0.083) | −0.005* (0.003) | 17.7 | 4,508 |
| **1961–2024 (preferred)** | **0.129** (0.060) | **−0.003** (0.002) | **18.8** | 6,711 |

*Notes: Cluster-robust SE in parentheses. Significance: \* p < 0.10, \*\* p < 0.05, \*\*\* p < 0.01.*

## Event study

![**Figure 1.** Event study of <treatment>. <Caption with method specification.>](figs_png/F1_event_study.png)

## Robustness

<Discuss Table 2. Highlight the most informative robustness checks.>

**Table 2.** Robustness checks.

| Check | β (SE) | N | Notes |
|:---|:---:|---:|:---|
| Drop X | 0.129 (0.060) | 6,393 | Coefficient stable |
| Subsample Y | ... | ... | ... |

## Discussion of estimate magnitude

<2-3 sentences interpreting the headline number. Compare to anchor paper. State if economically meaningful.>

# Discussion and Conclusion

## Reconciling the literature

<1 paragraph on how your finding relates to the prior debate.>

## <If applicable: any unexpected finding>

<1 paragraph on a non-headline finding worth discussion.>

## Policy implications

<1 paragraph. Be measured — your paper is one estimate, not a sufficient statistic for policy.>

## Limitations

<3-5 limitations. Each should be a real concern, not boilerplate. The fifth limitation should explicitly address the strongest reviewer critique you anticipate.>

## Future research

<3 specific future work directions. Each should be actionable, not vague.>

## Conclusion

<2-3 sentences. Restate finding and methodological lesson.>

# References

<Use Harvard Manchester / APA 7 / AER style depending on handbook. Format consistently. Include DOI / URL for each entry. Verify each via WebSearch before submission.>

# Appendix A. Reproducibility Note

<Brief description of the code pipeline. List the R scripts. Point to public data sources.>
