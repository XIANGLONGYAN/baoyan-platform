---
name: physical-verification
description: Use when a computed physics result must be verified independently of the code before it is trusted or published. Triggers on 物理验证, 五项检查, 验证结果, 结果对不对, 检查物理, 已知极限, verify the result, "is this right", "verify independently", "before I trust this", "check against a known limit", convergence check, symmetry check, self-consistency check, sanity check a result.
---

# Physical Verification (Stage 5)

## Repository contract
Repository-local instructions and explicit user constraints override this skill's defaults where they apply. Otherwise, follow this skill's default workflow and artifacts. Do not import rules from a different workflow category. Never commit, tag, or push unless that specific Git action is authorized by the user or repository policy.

## Overview
The most important stage, and **independent of code review**. The result passes only when every
applicable check has recorded evidence and every `N/A` has a defensible applicability reason. A
passing self-test inside the code does *not* count — verification
lives outside the code that produced the number. Apply every check that is meaningful for the result;
record an explicit `N/A` with a reason for a genuinely inapplicable check rather than fabricating
evidence. Your **domain pack** supplies the specific symmetries, limits, and correspondences.

## The five checks
1. **① Dimensions / units.** Every quantity carries the right units. Use `dimensional-analysis`.
2. **② Symmetries.** Verify analytically or numerically that the model/equations transform correctly
   under every applicable symmetry, applying the operators explicitly when appropriate. *(The domain
   pack lists which symmetries.)*
3. **③ Reduce to a known limit.** Tune parameters so the model degenerates to a solved sub-case and
   match a published or exact benchmark from `REFERENCES.md` or the repository-specified reference
   record. *(The domain pack names the solvable limits.)*
4. **④ Convergence, when a discretization/truncation exists.** Vary every mesh, size, order, or
   tolerance and **plot the convergence curve** — never rely on "it looks converged". Report the
   measured order. For a purely analytic result with no numerical knob, record `N/A — no
   discretization or truncation`; do not invent a curve. See `convergence-study`.
5. **⑤ Self-consistency.** Two independently-computed quantities must agree. *(The domain pack specifies
   which two — e.g. an invariant computed two independent ways.)*

## Output record
Record the checks in `VERIFICATION.md` using `templates/VERIFICATION.md` by default, or in the
repository-specified QA/verification artifact. Every applicable check needs evidence (a number or a
figure); an `N/A` needs a concrete applicability reason.

## Red flags
"The asserts pass so it's verified" · marking a numerical convergence check N/A despite an actual
mesh/cutoff · a symmetry claimed but never checked independently · a benchmark quoted from memory rather
than checked against an authoritative cited source · self-consistency between two of *your own*
methods sharing a convention (that is `external-anchor-doctrine`'s trap, not a check).
**Any of these means the check is not done.**
