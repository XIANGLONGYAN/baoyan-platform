---
name: phased-git-workflow
description: Use only when the user explicitly asks to commit, tag, or push research milestones, or repository policy already authorizes those Git actions. Triggers on commit results, 提交结果, 阶段提交, 打标签, 锁定结果, 里程碑, lock in, phase gate, git tag, "commit each phase", "tag the milestone", "push this phase", acceptance gate.
---

# Phased Git Workflow

## Repository contract
Repository-local instructions and explicit user constraints override this skill's defaults where they apply. Otherwise, follow this skill's default workflow and artifacts. Do not import rules from a different workflow category. Never commit, tag, or push unless that specific Git action is authorized by the user or repository policy.

## Overview
When Git mutation is authorized, results can be locked in as soon as they pass. Work proceeds in
phases; each finished phase must pass its applicable acceptance gate, then may be
committed/tagged/pushed only to the extent authorized. Without that authorization, persist the
checkpoint on disk and leave Git untouched.

## The cycle (per phase)
1. Confirm that the repository-defined acceptance gate for this milestone has passed (for example an
   executed test, reproduced calculation, completed review, or document check).
2. Confirm the exact authorized Git scope and inspect the working tree for unrelated changes.
3. If commit is authorized, stage only intended files and `git commit`.
4. If tagging is authorized, tag the accepted milestone using the repository's naming policy.
5. If pushing is authorized, push the intended branch/tags. Permission to commit is not permission to
   tag or push.

## Common mistakes
- Assuming that a passing result or an on-disk checkpoint grants permission to mutate Git.
- Committing artifacts that have not passed the acceptance gate applicable to their own workflow.
- Treating authorization to commit as authorization to tag or push.

Pairs with `checkpoint-and-resume` (persist every unit immediately).
