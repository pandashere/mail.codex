---
name: mail-controller-execution
description: Execution bootstrap contract for mail-controller runs (context files, checkpoints, reporting).
---

# Mail Controller Execution Skill

## Required Inputs

Before taking any action, read these files:

- `execution_context.json`
- `task_context.md`
- `checkpoint.md` (checkpoint)

## Checkpointing

Update `checkpoint.md` (checkpoint) as you reach major milestones and before any potentially risky operation.

## Final Report

At completion, produce a final JSON report that includes:

- `bootstrap_skill_loaded`: `true`
- References to `execution_context.json` and `task_context.md`

