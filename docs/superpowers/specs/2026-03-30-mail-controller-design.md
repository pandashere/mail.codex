# Mail Controller Design

Date: 2026-03-30

## Goal

Build an outbound-only remote control plane for Codex. Email is the first channel adapter, not the core system. The system must support multiple saved sessions, allow only one active execution at a time, and return an execution report whether Codex finishes normally or is interrupted.

## Confirmed Constraints

- The machine has no public IP and is behind NAT.
- There is no relay server under our control.
- Outbound network access exists.
- Codex sessions can be resumed after closure with new prompts and context.
- We do not rely on hot-updating the behavior of an already running turn.
- We do not rely on Codex polling external state files while a turn is running.
- Long-running work may be interrupted and restarted with new context.

## High-Level Decisions

- Use a generic controller with channel adapters. Email is only one adapter.
- Under the confirmed constraints, email is the recommended first outbound control channel because it requires no inbound reachability or self-hosted relay.
- Keep multiple tasks and sessions in state, but allow only one active execution.
- Use half-structured commands instead of natural language triggering.
- Default conflict policy is reject-when-busy.
- Support explicit `interrupt`, `force-run`, and `force-resume`.
- Support explicit lost-lock recovery.
- First runner implementation uses `codex exec` and `codex exec resume`.
- Reports are dual-path: Codex final report when available, controller fallback report otherwise.
- Add one required bootstrap skill for controlled executions.

## Architecture

### Components

1. `channel adapter`
   - Reads messages from an external channel.
   - Performs sender validation, subject validation, token validation, dedupe, and command parsing.
   - Sends structured replies.
   - Does not own session logic.

2. `controller`
   - The single source of truth for orchestration.
   - Owns task routing, active execution lock, conflict handling, task/session lookup, and runner invocation.
   - Decides whether a command is allowed to change execution flow.

3. `runner`
   - Encapsulates Codex invocation.
   - First implementation uses `codex exec` / `codex exec resume`.
   - Future implementations may use the app server protocol behind the same controller interface.

4. `state store`
   - Local SQLite database.
   - Stores tasks, sessions, commands, executions, dedupe state, and active runtime lock.

### Layer Boundaries

- Adapters do not know how sessions are resumed or interrupted.
- Runners do not decide whether a request is allowed.
- The controller is the only component allowed to mutate active execution ownership.
- State store is passive and does not embed orchestration logic.

## Execution Model

- Multiple tasks and multiple saved sessions are allowed.
- Exactly one execution may be active at a time.
- New work is rejected by default while an execution is active.
- `interrupt` explicitly stops the active execution.
- `force-run` and `force-resume` are atomic preemptive commands.
- Long-running work is changed by interrupting and then starting or resuming with new prompt/context.

## Command Model

### Trigger Format

The system accepts only explicit command blocks. The canonical form is:

```text
[codex-command]
request-id: <uuid-or-unique-id>
cmd: <command> [args...]
task: <task-name>
cwd: <absolute-path-or-known-alias>
session: <session-id-or-alias>
token: <shared-secret>
prompt:
<free text>
[/codex-command]
```

Only the required fields for a given command must be present.

The command block must be the first non-empty logical block in the plain-text body. Quoted text, forwarded content, signatures, and later body sections are ignored by the parser and must never trigger execution.

### Supported Commands

- `status`
- `list-sessions`
- `list-tasks`
- `switch`
- `run`
- `resume`
- `query`
- `interrupt`
- `force-run`
- `force-resume`
- `recover`
- `archive-session`

### Semantics

- `run`
  - Always creates a new session.
  - Reject if `session:` is supplied.
- `resume`
  - Reopens a known closed or idle session and appends new prompt/context.
  - Reuses an existing session and never creates a new one.
- `query`
  - Lightweight follow-up for the current or specified existing session.
  - Never creates a new session.
  - Intended for status/progress questions and does not change task defaults.
- `switch`
  - Changes controller-side default task or working directory only.
  - Does not start work by itself.
- `interrupt`
  - Stops the current active execution and does nothing else.
- `force-run`
  - Atomic `interrupt + run`.
- `force-resume`
  - Atomic `interrupt + resume`.
- `recover`
  - Reconciles a `lost` or stale active lock.
  - If the tracked process is gone, clears the lock.
  - If the tracked process still exists, attempts hard termination and then clears the lock on success.
- `archive-session`
  - Hides a non-active session from default listings but does not delete history.
  - `resume` of an archived session implicitly unarchives it.

### Resolution and Precedence Rules

- `current task`
  - means the controller's persisted default task selection
- `current session`
  - means the latest session recorded under the current task
- `run`
  - accepts `task` and optional explicit `cwd`
  - target cwd resolution order: explicit `cwd` > task cwd > controller default task cwd
- `resume`, `query`, `force-resume`
  - resolve target session in this order: explicit `session` > explicit `task.latest_session_id` > current session
  - reject if no session can be resolved
  - if `session` and `task` are both supplied, they must match or the command is rejected
  - explicit `cwd` is rejected in v1 for these commands to avoid ambiguity
  - target cwd resolution order: session cwd > task cwd > controller default task cwd
- `switch`
  - accepts `task`, `cwd`, or both
  - mutates controller defaults only when no execution is active
- `archive-session`
  - requires an explicit `session`
- `recover`
  - has no task or cwd targeting; it acts only on the recorded active lock

### Task Lifecycle

- A task is a named durable work context with a canonical cwd.
- Unknown task names are not auto-created silently.
- A new task is created only when a command explicitly provides both `task` and `cwd`.
- In v1, task creation is permitted through:
  - `switch` with both `task` and `cwd`
  - `run` with both `task` and `cwd`
- `switch` with a known task and new `cwd` updates that task's canonical cwd, but only when no execution is active.
- `run` with explicit `cwd` against an existing task changes the execution cwd for that run only and does not mutate the task's canonical cwd.
- `resume` and `query` never mutate task cwd in v1.

## State Model

### Task

Represents a durable work context.

Suggested fields:

- `task_id`
- `name`
- `cwd`
- `description`
- `default_prompt_prefix`
- `default_context_refs`
- `latest_session_id`
- `session_ids`
- `created_at`
- `updated_at`
- `archived`

### Session

Represents a Codex thread/session identity.

Suggested fields:

- `session_id`
- `task_id`
- `runner_type`
- `codex_thread_id`
- `status`
- `cwd`
- `last_prompt_digest`
- `last_user_command_id`
- `started_at`
- `last_active_at`
- `closed_at`
- `summary`
- `archived`

### Command

Represents one inbound control request.

Suggested fields:

- `command_id`
- `request_id`
- `source_type`
- `source_message_id`
- `source_sender`
- `raw_payload_ref`
- `parsed_command`
- `target_task_id`
- `target_session_id`
- `status`
- `decision_reason`
- `result_summary`
- `created_at`
- `finished_at`

### Execution

Represents a concrete runner invocation. This is required because one session may be resumed many times.

Suggested fields:

- `execution_id`
- `command_id`
- `session_id`
- `pid`
- `state`
- `started_at`
- `ended_at`
- `last_event_at`
- `exit_reason`
- `report_status`
- `report_payload`
- `last_message_path`

### Runtime Lock

Represents the active execution ownership.

Suggested fields:

- `active_session_id`
- `active_task_id`
- `active_command_id`
- `active_execution_id`
- `lock_state`
- `since`
- `heartbeat_at`

## Conflict Handling

### Default Rule

When an execution is active:

- allow `status` and `list-*`
- reject `run`, `resume`, `query`, and execution-changing `switch`
- allow `interrupt`
- allow `force-run`
- allow `force-resume`
- allow `recover`

### Interrupt

`interrupt` changes the lock to `interrupting`, gives the runner a short grace period, and then either:

- records a Codex-produced final report if one arrives quickly, or
- force-stops the execution and emits a controller fallback report

The lock returns to `idle` after the execution reaches a terminal state.

### Force Commands

`force-run` and `force-resume` are single controller actions:

1. mark current execution as interrupting
2. attempt short graceful stop
3. persist interrupt report or fallback report
4. start the successor execution while lock is in `handoff`
5. on first runner-start confirmation, transfer active ownership and mark success
6. if successor start fails before first runner-start confirmation, clear the lock back to `idle`, mark the force command failed, and do not leave a phantom active owner
7. reply with either takeover success or takeover failure

### CLI Interrupt Contract

The v1 CLI runner must implement interrupts using process-group control:

1. start each `codex exec` or `codex exec resume` in its own process group
2. record both pid and process-group id in the execution record
3. on `interrupt`, send `SIGINT` to the process group
4. wait for the configured short grace period
5. if the process group is still alive, send `SIGTERM`
6. wait a short hard-stop timeout
7. if the process group is still alive, send `SIGKILL`
8. classify the result as:
   - `interrupted` if the group exits during graceful stop
   - `force_killed` if the group exits only after hard stop
   - `lost` if the group cannot be proven dead

If stdout/json capture is incomplete after termination, the controller must emit a fallback report from checkpoint and last-known state.

## Reporting Model

Every execution must end with a report.

### Report Sources

1. `codex_final`
   - Used when Codex exits normally or produces a final answer during the grace period.

2. `controller_fallback`
   - Used when Codex is interrupted, crashes, stalls, or disappears.

### Report Shape

The report should include:

- `execution_status`
- `report_source`
- `bootstrap_skill_loaded`
- `summary`
- `current_task`
- `current_session`
- `cwd`
- `last_known_action`
- `artifacts_or_changes`
- `next_recommended_action`
- `needs_attention`

### Runner Support

The CLI runner should use:

- `--json` for event capture
- `--output-last-message` for durable final output capture

Structured final-report enforcement is split by command path:

- `run`
  - use `--output-schema` plus `--output-last-message`
- `resume` and `query`
  - use `--output-last-message`
  - enforce the JSON report contract through the bootstrap prompt
  - parse and validate the final message after the fact
  - fall back to a controller fallback report if validation fails

### Interrupt Policy

The default policy is fast switching:

- grace period is short, on the order of 3-5 seconds
- if a structured Codex report is not available quickly, fall back immediately
- successful takeover is more important than waiting for a high-quality shutdown summary

### Heartbeat

Heartbeat is used only to detect runner liveness and stalls:

- process still alive
- JSON event stream still advancing
- execution classified as `running`, `stalled`, `terminated`, or `lost`

Heartbeat is not used as a mechanism for hot control or for waking Codex to summarize.

## Bootstrap Skill

One required skill must exist for all controlled executions.

Suggested name:

- `mail-controller-execution`

### Skill Responsibilities

- Recognize the execution as controller-driven remote work.
- Read controller-provided execution context.
- Read task-level context.
- Avoid assuming interactive user feedback will be available immediately.
- Write checkpoint updates at meaningful execution boundaries.
- Produce a structured final report at completion.

### Inputs Prepared by Controller

For each execution the controller prepares:

- `execution_context.json`
  - command metadata, task, session, cwd, mode, risk flags, report schema path
- `task_context.md`
  - stable task-specific guidance
- `checkpoint.md`
  - per-execution progress file

### Activation and Enforcement

The bootstrap skill is not optional prompt advice. The controller must enforce it for every `run`, `resume`, and `query` execution by:

1. performing a runner preflight that verifies the skill is installed and readable
2. prepending a non-user-editable bootstrap prompt that explicitly requires the named skill
3. passing the context file paths in that bootstrap prompt
4. requiring the final structured report to include an acknowledgement that the bootstrap flow was loaded
5. rejecting the execution before start if preflight fails

The bootstrap preamble is controller-owned text, not part of user-provided prompt content.

### Checkpoint Policy

The skill updates `checkpoint.md` at:

- execution start
- major phase boundaries
- before high-risk actions
- when blocked

This improves fallback report quality after interrupts without requiring runtime hot reload.

## Security Rules

Email commands are accepted only when all conditions hold:

- sender is allowlisted
- subject contains a fixed prefix such as `[codex]`
- the first non-empty body block is a valid `[codex-command] ... [/codex-command]` envelope
- both `request-id` and `cmd` are present
- the `(sender, request-id)` pair has not already produced a state-changing execution
- shared secret token matches

Additional rules:

- parse only known command fields
- reject commands found only inside quoted or forwarded content
- reject malformed or partial high-risk commands
- always send a structured accept/reject reply
- avoid leaking unnecessary local system details in replies

## Failure Handling

The system should fail closed.

- adapter failure: do not mutate execution state
- parser failure: reject and reply with a parse error
- state store failure: reject state-changing commands
- unknown active lock state: reject high-risk commands
- runner failure: mark execution failed or lost, emit fallback report, and clear lock conservatively
- failed interrupt: mark the execution `lost`, allow `status` and `recover`, and reject other high-risk commands until reconciliation succeeds

### Lost Lock Recovery

The system must have a remote recovery path:

1. `recover` checks whether the tracked pid still exists.
2. If the pid does not exist, the controller marks the execution terminal, clears the lock, and emits a recovery report.
3. If the pid exists, `recover` attempts hard termination.
4. If hard termination succeeds, the controller clears the lock and emits a recovery report.
5. If hard termination fails, the lock remains `lost`, the system stays in safe mode, and only `status` and `recover` remain available.

Before any accepted `run`, `resume`, `force-run`, or `force-resume`, the controller also performs automatic stale-lock reconciliation. If reconciliation succeeds, execution may continue. If not, the command is rejected with `recovery_required`.

## MVP Scope

### Included

- email adapter
- SQLite state store
- single active execution lock
- task/session/command/execution tracking
- `status`, `list-sessions`, `list-tasks`
- `switch`
- `run`, `resume`, `query`
- `interrupt`, `force-run`, `force-resume`
- `recover`
- `archive-session`
- structured reporting with fallback reports
- required bootstrap skill

### Excluded

- natural language command inference
- multiple active executions
- runtime hot-updating of instructions
- Codex polling external state files during a turn
- app-server runner in v1
- automatic job queueing
- rich UI

## Acceptance Criteria

- Non-command email does not trigger execution.
- Quoted or forwarded old command text does not trigger execution.
- A valid command email causes at most one state-changing execution for a given `(sender, request-id)` pair.
- Reply delivery is retry-safe; duplicate replies are allowed, duplicate state changes are not.
- Multiple sessions can be stored and listed.
- At most one execution is active.
- Busy default rejection works.
- Task and working-directory switching works when no execution is active.
- `interrupt`, `force-run`, and `force-resume` work.
- `recover` can remotely clear a stale or lost active lock when the tracked process is gone or can be force-killed.
- Basic session management works, including listing and archiving saved sessions.
- A report is returned after both normal completion and interrupted execution.
- Closed sessions can be resumed with new prompt/context.
- The bootstrap skill is required and validated before controlled execution starts.

## Open Points For Implementation Plan

- exact email transport choice and polling strategy
- alias rules for `task` and `session`
- concrete report JSON schema
