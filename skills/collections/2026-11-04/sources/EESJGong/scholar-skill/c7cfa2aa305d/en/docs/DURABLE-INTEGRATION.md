# ScholarSkill × Durable Task Runner Integration Guide

**Version**: v1.0.0  
**Last Updated**: 2026-03-18

---

## Why This Integration Matters

### Scenario Comparison

| Scenario | Without Durable | With Durable |
|------|------|------|
| **L3 deep reading** (2.5 hours) | ❌ interruption means starting over | ✅ can resume after interruption |
| **Batch reading** (10+ papers) | ❌ no progress tracking | ✅ real-time progress visibility |
| **Weekly consolidation** (60-90 min) | ❌ no persistent state | ✅ scheduled execution + saved state |
| **Crash recovery** | ❌ data and progress are easy to lose | ✅ automatic recovery |
| **Task orchestration** | ❌ purely sequential | ✅ parallelism + dependency management |

---

## Installation

```bash
# Install durable-task-runner
clawhub install durable-task-runner

# Verify installation
clawhub list | grep durable
```

---

## Configuration

### Automatic Detection

The setup script checks for `durable-task-runner` automatically:

```bash
python en/scripts/configure.py auto --vault-path "/your/Obsidian/Vault"
```

**Example output**
```text
INFO Checking dependency skills...
OK arxiv-watcher installed
OK durable-task-runner installed (durable orchestration)
WARN academic-research-hub missing
```

### Manual Configuration

Edit `~/.openclaw/workspace-scholar/config/scholar.yml` (or `~/.openclaw/workspace/config/scholar.yml`):

```yaml
advanced:
  enable_durable_runner: true

  # Use durable execution for L3 deep reading
  l3_use_durable: true

  # Use durable execution for batch reading
  batch_use_durable: true

  # Use durable execution for weekly consolidation
  consolidation_use_durable: true

  durable:
    # Database path
    db_path: ~/.openclaw/workspace/durable/runner.db

    # Artifact output root
    artifact_root: ~/.openclaw/workspace/durable/artifacts

    # Heartbeat interval in seconds
    heartbeat_interval: 30

    # Task timeout in minutes
    task_timeout: 300
```

---

## How to Use It

### L3 Deep Reading (Durable Enabled Automatically)

```bash
openclaw scholar read paper.pdf --level L3
```

**Progress display**
```text
Task: l3-reading-20260318-001 | L3 Deep Reading: ArXiv:2407.19354
Overall: 45% (9/20 steps)
Current Phase: Memory extraction

Completed Since Last Update:
- step-005 note generation complete (10.2KB)
- step-006 Semantic Memories extracted (5 items)

In Progress:
- step-007 extracting Episodic Memories

Next:
- step-008 extracting Procedural Memories

Risks/Blocks:
- none

Control:
- pause | resume | cancel | recover_stalled_tasks
```

---

### Batch Reading (Durable Enabled Automatically)

```bash
openclaw scholar batch read ./papers/*.pdf --level L2
```

**Progress display**
```text
Task: batch-reading-20260318-001 | Batch Reading: 10 papers
Overall: 30% (3/10 papers)
Current Phase: Paper #4 - L2 Standard Reading

Completed Since Last Update:
- paper-003 read complete (ArXiv:2407.19354)
- paper-003 note generated (4.2KB)
- paper-003 memories extracted (6 items)

In Progress:
- paper-004 reading (45%)

Next:
- paper-005 ArXiv:2403.12345

Risks/Blocks:
- none

Control:
- pause | resume | cancel | skip_paper | recover_stalled_tasks
```

---

### Weekly Consolidation (Durable Enabled Automatically)

```bash
openclaw scholar consolidate --week 2026-W12
```

**Progress display**
```text
Task: consolidation-20260318-001 | Weekly Consolidation: 2026-W12
Overall: 60% (6/10 steps)
Current Phase: Merge duplicate memories

Completed Since Last Update:
- step-003 merged Semantic Memories (2 duplicate groups)
- step-004 flagged conflicting conclusions (1 group)

In Progress:
- step-006 outputting 3 stable rules for the week

Next:
- step-007 updating resident memory blocks

Risks/Blocks:
- none

Control:
- pause | resume | cancel | recover_stalled_tasks
```

---

## Advanced Features

### Task Control

```bash
# Pause a task
openclaw scholar task pause l3-reading-20260318-001

# Resume a task
openclaw scholar task resume l3-reading-20260318-001

# Cancel a task
openclaw scholar task cancel l3-reading-20260318-001

# Check task status
openclaw scholar task status l3-reading-20260318-001

# View task report
openclaw scholar task report l3-reading-20260318-001
```

---

### Crash Recovery

If the session is interrupted by network problems, system crashes, or similar issues, tasks can be recovered:

```bash
# Recover all stalled tasks
openclaw scholar recover

# Recover a specific task
openclaw scholar task recover l3-reading-20260318-001
```

**Recovery flow**
1. scan all tasks currently marked `RUNNING`
2. check whether the heartbeat timed out (default: 5 minutes)
3. requeue timed-out tasks
4. continue from the interruption point

---

### Parallel Processing (Batch Reading)

```bash
# Read papers in parallel, processing 3 at a time
openclaw scholar batch read ./papers/*.pdf --parallel 3
```

**Notes**
- the default is `--parallel 1` (sequential execution)
- higher parallelism improves throughput but increases resource usage
- recommended value: CPU cores minus 1

---

## Task State Machine

```text
PENDING -> QUEUED -> RUNNING -> COMPLETED
                    ↓
                 FAILED -> RETRY -> QUEUED
                    ↓
                 BLOCKED (waiting for human intervention)
```

**State meanings**
- **PENDING**: task created, waiting for planning
- **QUEUED**: steps queued and waiting to run
- **RUNNING**: step actively executing
- **COMPLETED**: task finished
- **FAILED**: step failed and may be retried
- **BLOCKED**: task is blocked and needs human action

---

## Troubleshooting

### Problem 1: Task appears stuck

**Symptom**: progress does not update for a long time

**Fix**
```bash
# 1. Check task status
openclaw scholar task status <task_id>

# 2. Check logs
cat ~/.openclaw/workspace/logs/scholar.log

# 3. Recover stalled tasks
openclaw scholar recover

# 4. If it still fails, cancel and rerun
openclaw scholar task cancel <task_id>
openclaw scholar read paper.pdf --level L3
```

---

### Problem 2: `durable-task-runner` is not installed

**Symptom**
```text
WARN durable-task-runner missing (recommended for L3 / batch processing)
```

**Fix**
```bash
# Install
clawhub install durable-task-runner

# Verify
clawhub list | grep durable

# Or verify with OpenClaw
openclaw skills list
openclaw skills info durable-task-runner
```

---

### Problem 3: Cannot recover after failure

**Symptom**: task state is `FAILED` or `BLOCKED`

**Fix**
```bash
# 1. Inspect the detailed error
openclaw scholar task report <task_id> --verbose

# 2. Fix the root cause (for example, a corrupt paper file)

# 3. Retry the failed step
openclaw scholar task retry <task_id> --step <step_id>

# 4. Or skip the failed step
openclaw scholar task skip <task_id> --step <step_id>
```

---

## Performance Comparison

### L3 Deep Reading (2.5 hours)

| Metric | Without Durable | With Durable |
|------|------|------|
| **Interruption recovery** | ❌ start over | ✅ continue from interruption point |
| **Progress visibility** | ❌ black box | ✅ real-time visibility |
| **Crash risk** | high | low |
| **User experience** | stressful | calm and controllable |

### Batch Reading (10 papers)

| Metric | Without Durable | With Durable |
|------|------|------|
| **Total time** | ~7.5 hours | ~7.5 hours |
| **Progress tracking** | ❌ cannot pause safely | ✅ pause / resume anytime |
| **Parallel processing** | ❌ sequential only | ✅ concurrency supported |
| **Failure handling** | ❌ rerun everything | ✅ retry only failed papers |

---

## Best Practices

### 1. Always enable Durable for long tasks

**Recommended config**
```yaml
advanced:
  l3_use_durable: true
  batch_use_durable: true
  consolidation_use_durable: true
```

### 2. Set a reasonable timeout

```yaml
advanced:
  durable:
    task_timeout: 300
    heartbeat_interval: 30
```

### 3. Check task state regularly

```bash
# List all active tasks
openclaw scholar task list

# Check one specific task
openclaw scholar task status <task_id>
```

### 4. Prefer pause over cancel

If you need to stop for a while:

```bash
# Recommended: pause (recoverable)
openclaw scholar task pause <task_id>

# Not recommended: cancel (progress is lost)
openclaw scholar task cancel <task_id>
```

---

## Related Resources

- [Durable Task Runner repository](https://github.com/shengjie/durable-task-runner)
- [ScholarSkill Configuration Guide](CONFIGURATION.md)
- [ScholarSkill README](../README.md)

---

Integration complete. Enjoy more reliable long-running task handling.
