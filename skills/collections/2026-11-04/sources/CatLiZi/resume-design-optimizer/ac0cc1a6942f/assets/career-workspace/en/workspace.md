# Local Resume Workspace

This is a private, local-first workspace for maintaining career facts and deriving versioned resumes.

- `facts/` is the source of truth.
- `targets/` stores job, program, and audience-specific requirements.
- `drafts/` stores editable master and tailored work in progress.
- `deliverables/` stores HTML/PDF snapshots generated from approved drafts.
- `qa/` stores claim, render, density, font, and extraction checks.
- `backups/` preserves original resumes before any local edit.

The root `.gitignore` denies all workspace content by default except this guide and the ignore file. Do not weaken that rule for a public repository. This initializer does not start Git, monitor files, ingest documents, or upload anything.
