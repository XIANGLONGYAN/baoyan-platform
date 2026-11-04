# Task: IMRaD Research Paper

## Scope

Empirical paper, computational/ML paper, or resource paper for journal/conference.

## Workflow

1. Venue intelligence → `venue_profile.yaml`
2. Discovery (15–40 sources typical; quality over quantity)
3. Outline + claim-evidence map
4. Stage 1: section bullets with word budgets
5. Stage 2: full prose per section
6. AI-voice audit + citation scripts

## IMRaD structure

| Section | Content | Typical % |
|---------|---------|-----------|
| Abstract | Problem, method, result, conclusion | 150–300 words |
| Introduction | Context → gap → contributions (3–5 bullets in outline only) | 15–20% |
| Related Work | Thematic; end with positioning | 10–15% |
| Methods | Reproducible detail | 15–25% |
| Results | Figures first; no interpretation | 20–25% |
| Discussion | Interpretation, limitations, future | 15–20% |
| Conclusion | Takeaways, not repetition | 1–2 paragraphs |

## ML / CS variant

May use: Introduction → Related Work → Method → Experiments → Discussion → Conclusion.

Include: baselines, ablations, compute budget, seeds, data splits.

## Contributions block (Introduction end)

```latex
The main contributions of this work are:
\begin{itemize}
  \item ...
\end{itemize}
```

Convert to prose if venue prohibits bullets in main text.

## Figures

Each figure: one takeaway sentence in caption's first line. Refer to every figure in text before it appears.

## Template

Start from [templates/ieee-conference.tex](../templates/ieee-conference.tex) or venue official template.
