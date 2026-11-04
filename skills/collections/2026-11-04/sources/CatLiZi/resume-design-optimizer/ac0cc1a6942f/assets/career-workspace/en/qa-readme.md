# Resume QA

Store internal claim maps, audit findings, render reports, text extractions, interview-risk checks, and delivery checklists here. Never place private source documents or real identity artifacts in a public QA report.

A final resume is ready only when its current HTML and derived PDF pass the required claim, visual, density, page, font, and text-extraction checks.

Bind QA to the exact delivery version:

```text
qa/<target-id>/v001/
  qa-report.md
  extracted-text.txt
  rendered-pages/
```

The QA report must match the HTML/PDF SHA-256 values in `deliverables/<target-id>/v001/manifest.json`. Any file change invalidates the previous QA result.
