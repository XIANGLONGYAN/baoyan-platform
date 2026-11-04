---
name: checkpoint-and-resume
description: Use during any multi-step task that could be interrupted by a token limit, lost charge, or session end — persist each finished unit immediately and keep a resume protocol so nothing done is ever lost. Triggers on 断点续传, 断点, 续跑, 接着做, 中断恢复, 上次做到哪, checkpoint, resume, "pick up where we left off", "continue the task", "don't lose work", "save state", save progress, long task, token limit, "in case it stops", batch of files.
---

# Checkpoint & Resume

## Repository contract
Repository-local instructions and explicit user constraints override this skill's defaults where they apply. Otherwise, follow this skill's default workflow and artifacts. Do not import rules from a different workflow category. Never commit, tag, or push unless that specific Git action is authorized by the user or repository policy.

## Overview
Finished work must survive a sudden stop (token cutoff, dead battery, crash). The rule: **the moment a
unit is done, it is on disk and recorded** — never held only in memory or "to be written at the end".

## Practice
1. **Write each finished unit to disk immediately** in the repository's existing structure, not as a
   big end-of-run dump.
2. **Update the repository-specified progress carrier** when one exists; otherwise use the default
   `PROGRESS.md` / `BUILD-PROGRESS.md`. **First unfinished unit = the next task.**
3. **Maintain a resume protocol** in the repository-specified bootstrap location, or in `CLAUDE.md` by
   default: what to read first, how to find the next task, and which sanity check to run. Reuse an
   existing protocol instead of creating a second one.
4. **Treat disk persistence and Git history as separate permissions.** Commit a finished unit only when
   the user or repository policy authorizes it; tag and push require their own authorization. See
   `phased-git-workflow` only after that gate is satisfied.

## Red flags — STOP
- Holding several finished files unwritten "to save round-trips" — write them now.
- "I'll update the progress file at the end" — update it per unit; the end may never come.
- No resume protocol, or creating a second progress source of truth instead of updating the first.

## Common mistakes
- A progress carrier that is updated in bulk after the fact — it no longer reflects the true recoverable point.
- Finished results kept only in the conversation, lost when the session ends.
