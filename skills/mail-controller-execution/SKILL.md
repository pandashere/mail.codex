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

At completion, produce a final JSON report that matches the report schema exactly.

Requirements:

- Read `execution_context.json` and locate `report_schema_path`.
- Read the JSON Schema file at `report_schema_path` and follow it as the source of truth.
- The final JSON report must match the report schema exactly (no extra fields, no missing required fields).
- Do not add extra fields. The validator rejects any unexpected keys.
- Treat `bootstrap_skill_loaded=true` as a required bootstrap marker.
- Include `"bootstrap_skill_loaded": true` in the final JSON report.
- Populate `completed_work` with the concrete work that was finished in this execution.
- Populate `modified_files` with file paths that were changed; use `[]` if nothing was modified.
- Populate `pending_work` with remaining TODOs or follow-up tasks; use `[]` if nothing is pending.
