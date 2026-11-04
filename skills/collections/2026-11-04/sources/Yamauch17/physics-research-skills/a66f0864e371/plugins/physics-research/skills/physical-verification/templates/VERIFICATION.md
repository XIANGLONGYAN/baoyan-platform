# VERIFICATION — <result>

<!-- Default template. Use a repository-specified QA/verification format when one exists. -->

> Stage 5. Independent of the code. Each check needs EVIDENCE (a number or a figure), never just an
> assertion. Every applicable check needs evidence; a genuinely inapplicable check needs an explicit
> N/A reason.

- [ ] **① Units / dimensions** — <quantity> has units [...]; checked via dimensional-analysis.
      evidence: ...
- [ ] **② Symmetries** — <symmetry/operator> checked by <independent analytic or numerical method>; evidence: ...
- [ ] **③ Known limit** — reduced to <limit>; got <number> vs published <number> (`REFERENCES.md` or repository-specified reference record, cite).
- [ ] **④ Convergence** — knob <k>: curve `figures/conv_<k>.png`; measured order = ... (or `N/A — no discretization/truncation`)
- [ ] **⑤ Self-consistency** — <quantity A> = <quantity B>: <n> = <n>.

**Verdict:** PASS only if every applicable box has evidence and every N/A has a valid reason. A passing
in-code assert does NOT substitute for an independent check.
