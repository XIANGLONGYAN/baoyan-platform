# Deliverable Versions

Keep HTML and PDF together by target and version:

```text
deliverables/<target-id>/v001/
  resume.html
  resume.pdf
  manifest.json
```

The manifest records target ID, source draft revision, build time, SHA-256 for HTML and PDF, template/profile, claim-gate status, and matching QA directory. Never replace files inside an issued `vNNN`; create a new version. If either hash changes, the previous QA status is stale.
