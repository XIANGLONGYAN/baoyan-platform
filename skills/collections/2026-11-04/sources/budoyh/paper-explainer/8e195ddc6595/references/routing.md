# Paper Routing

Use this file to decide how to read and explain the paper before writing.

## 1. Route Selection

Classify the paper from the paper itself, not from guesswork.

### Route: `survey` / `review`

Strong indicators:

- the title contains `survey`, `review`, `overview`, or `taxonomy`
- the paper spends large space summarizing prior work instead of proposing one new method
- there are taxonomy figures, comparison tables, or sections like `Challenges`, `Open Problems`, `Future Directions`
- the contribution is a framework for organizing the field

### Route: `method`

Strong indicators:

- the paper proposes a new algorithm, model, training method, or inference method
- the central contribution is the method itself rather than a platform or a broad review
- sections focus on formulation, architecture, optimization, ablations, and comparisons

### Route: `system`

Strong indicators:

- the contribution is a platform, runtime, workflow, architecture, deployment system, or end-to-end engineering stack
- the paper emphasizes components, orchestration, latency, throughput, reliability, safety, or infrastructure tradeoffs
- diagrams show modules, services, execution pipelines, or interaction graphs

### Route: `empirical`

Strong indicators:

- the contribution is mainly experimental evidence, benchmarking, observational findings, or a dataset-driven study
- the paper focuses on evaluation design, findings, trends, and threats to validity more than a new method

If more than one route fits, choose the route that best explains the paper's main contribution. Keep the original section order either way.

## 2. Reading Workflow for `survey`

Extract in this order:

1. What scope of literature the survey claims to cover
2. How the paper defines the core object or problem
3. Its organizing framework: taxonomy, conceptual framework, knowledge gaps, threat model, pipeline, or dimensions
4. Each numbered section and subsection
5. Takeaways, future directions, limitations, or open problems
6. The role of each major figure and table

When writing:

- preserve the survey's numbered structure
- do not collapse several sections into one generic summary
- keep named taxonomies, figures, tables, takeaways, and future directions
- if a term matters later, explain it at first use instead of waiting for a glossary

## 3. Reading Workflow for `method`

Extract in this order:

1. What problem is being solved
2. What the task setup, assumptions, and inputs/outputs are
3. What the method changes relative to prior work
4. Core method components, training/inference flow, and algorithm steps
5. Experimental setup: datasets, baselines, metrics, ablations
6. Main results, limitations, and the real contribution

When writing:

- explain why each method component exists, not only what it is called
- explain formulas and algorithms conceptually unless symbolic details are essential
- separate claimed gains from actually demonstrated gains

## 4. Reading Workflow for `system`

Extract in this order:

1. What end-to-end problem the system solves
2. Major components and how data or control flows between them
3. Interfaces to users, models, tools, storage, or infrastructure
4. Reliability, safety, latency, throughput, cost, or deployment constraints
5. Evaluation setup and system-level evidence
6. Limitations and operational risks

When writing:

- explain the system as a pipeline or architecture, not as isolated modules
- make tradeoffs explicit
- distinguish proposed architecture from evaluation environment

## 5. Reading Workflow for `empirical`

Extract in this order:

1. Research questions or hypotheses
2. Dataset, task, or benchmark setup
3. What variables are controlled or compared
4. Metrics and evaluation protocol
5. Main findings, subgroup effects, and caveats
6. Threats to validity and scope limits

When writing:

- keep the difference between evidence and interpretation clear
- do not overstate causal claims if the paper only shows correlation or benchmark behavior
- explain what the findings mean in practice
