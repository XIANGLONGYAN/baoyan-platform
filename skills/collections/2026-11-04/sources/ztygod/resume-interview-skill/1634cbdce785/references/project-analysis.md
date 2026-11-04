# Local project analysis

Use this reference when the candidate asks for questions or answers about the current project.

## Inspection

Inspect the repository before writing questions:

1. Read repository instructions and the main README.
2. Identify languages, frameworks, manifests, entry points, and important modules.
3. Trace representative request, data, state, or agent flows through the implementation.
4. Inspect tests, configuration, deployment files, error handling, and observability when present.
5. Use version-control history only when it is available and relevant. Do not treat repository authorship as proof that the candidate personally implemented every file.

Avoid exhaustive file dumps. Prioritize files that support architecture, important mechanisms,
trade-offs, failure behavior, and likely ownership questions.

## Evidence levels

Classify claims used in answers:

- `verified`: directly supported by readable code, configuration, documentation, resume text, or candidate statements.
- `inferred`: a reasonable interpretation of verified evidence that is not explicitly documented.
- `rehearsal`: a plausible interview-practice detail permitted by the candidate but not verified.
- `missing`: required detail that cannot be established.

Repository presence proves that a mechanism exists, not why it was chosen, who implemented it,
whether it ran in production, or what business result it produced. Treat those as `missing`
unless another source supports them.

## Question selection

Prefer questions about:

- The end-to-end architecture and data flow
- Why key technology or abstraction choices fit the constraints
- The hardest implementation mechanism visible in code
- Error handling, retries, consistency, security, performance, and scaling limits
- Tests and how important behavior is verified
- What the candidate personally owned
- Current limitations and the next redesign

Tie each question to concrete repository paths or concise resume evidence.
