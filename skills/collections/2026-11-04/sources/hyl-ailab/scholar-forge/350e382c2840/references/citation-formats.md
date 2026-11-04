# Citation Formats Quick Reference

Manage all references in `references.bib`. Never hand-maintain the reference list in body text.

## IEEE (numbered)

```latex
Recent advances~\cite{smith2024} show promise.
Multiple studies~\cite{a2023,b2024,c2022} confirm this.
```

BibTeX entry minimum: `author`, `title`, `journal` or `booktitle`, `year`.

## APA 7 (author-date, biblatex)

```latex
\usepackage[style=apa]{biblatex}
\addbibresource{references.bib}
% Parenthetical: \parencite{smith2024}
% Narrative: \textcite{smith2024}
```

## ACM

Similar to IEEE numbered; use official `acmart` class and `\cite{key}`.

## GB/T 7714

See [chinese-academic.md](chinese-academic.md). Use `biblatex-gb7714` package.

## Required BibTeX fields

| Type | Required |
|------|----------|
| @article | author, title, journal, year |
| @inproceedings | author, title, booktitle, year |
| @book | author, title, publisher, year |

Always add `doi` when available. Use `url` + `urldate` for web-only sources.

## In-text integration patterns

- **Agreement:** "Several studies~\cite{a,b} report..."
- **Contrast:** "While~\cite{a} uses CNNs,~\cite{b} favors transformers."
- **Single study depth:** "Smith et al.~\cite{smith2024} proposed..."

Avoid citation dumps (5+ citations with no synthesis). Group by theme, not chronology alone.
