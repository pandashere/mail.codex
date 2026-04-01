from __future__ import annotations

from contextlib import contextmanager
from dataclasses import asdict, dataclass, is_dataclass
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from typing import Any, Iterator
from uuid import uuid4

from mail_controller import bootstrap as bootstrap_module
from mail_controller import context as context_module
from mail_controller import reporting as reporting_module
from mail_controller.config import Config, load_config
from mail_controller.context import ExecutionContextPaths
from mail_controller.parser import ENVELOPE_END, ENVELOPE_START
from mail_controller.store import Session, Store


TERMINAL_COMMAND_STATUSES = {"succeeded", "failed", "rejected"}
VISIBLE_LOCK_STATES = {"idle", "running", "interrupting", "handoff", "lost"}
BUSY_REJECT_COMMANDS = {"run", "resume", "query", "switch", "archive-session"}
STARTING_RECOVERY_GRACE_SECONDS = 5.0
REMOTE_COMMANDS = (
    "help",
    "status",
    "list-sessions",
    "list-tasks",
    "switch",
    "run",
    "resume",
    "query",
    "archive-session",
    "interrupt",
    "force-run",
    "force-resume",
    "recover",
)


class ControllerError(RuntimeError):
    """Base controller error."""


class ControllerBusyError(ControllerError):
    """Raised when a state-changing command is attempted while busy."""


@dataclass(frozen=True)
class _ParsedCommand:
    command: str
    task_name: str | None
    cwd: str | None
    session_id: str | None
    prompt: str
    raw: dict[str, Any]


@dataclass(frozen=True)
class _ExecutionRef:
    execution_id: str
    command_id: str
    session_id: str
    task_name: str
    cwd: str
    state: str
    pid: int | None
    process_group_id: int | None
    last_message_path: Path


class _BootstrapFacade:
    def __init__(self, config: Config) -> None:
        self._config = config

    def verify_skill_installed(self, skill_dir: Path, skill_name: str) -> Path:
        return bootstrap_module.verify_skill_installed(skill_dir, skill_name)

    def build_bootstrap_prompt(
        self,
        *,
        skill_name: str,
        execution_context_path: Path,
        task_context_path: Path,
        checkpoint_path: Path,
    ) -> str:
        return bootstrap_module.build_bootstrap_prompt(
            skill_name=skill_name,
            execution_context_path=execution_context_path,
            task_context_path=task_context_path,
            checkpoint_path=checkpoint_path,
        )

    def schema_path(self) -> Path:
        return Path(__file__).resolve().parents[2] / "schemas" / "final_report.schema.json"


class Controller:
    def __init__(
        self,
        *,
        store: Store,
        runner: Any,
        config: Config | Any | None = None,
        bootstrap: Any | None = None,
        context: Any = context_module,
        reporting: Any = reporting_module,
    ) -> None:
        self.store = store
        self.runner = runner
        self.config = load_config() if config is None else config
        self.bootstrap = bootstrap or _BootstrapFacade(self.config)
        self.context = context
        self.reporting = reporting
        self._active_command_id: str | None = None
        self._transient_command_id: str | None = None
        self._inline_delivery_targets: dict[str, tuple[str, str, str]] = {}

    def handle(self, parsed_command: dict[str, Any] | Any) -> dict[str, Any]:
        self._transient_command_id = None
        command = self._normalize_command(parsed_command)
        self._require_idle_or_recoverable(command)
        if command.command == "help":
            return self._help()
        if command.command == "status":
            return self._status()
        if command.command == "list-sessions":
            return self._list_sessions()
        if command.command == "list-tasks":
            return self._list_tasks()
        if command.command == "switch":
            return self._switch_defaults(command)
        if command.command == "run":
            return self._start_run(command)
        if command.command == "resume":
            return self._handle_resume(command)
        if command.command == "query":
            return self._handle_query(command)
        if command.command == "archive-session":
            return self._archive_session(command)
        if command.command == "interrupt":
            return self._interrupt_active_if_needed(for_handoff=False)
        if command.command == "force-run":
            return self._handle_force_run(command)
        if command.command == "force-resume":
            return self._handle_force_resume(command)
        if command.command == "recover":
            return self._handle_recover()
        raise ControllerError(f"unsupported command: {command.command}")

    def handle_inbound(
        self,
        envelope: dict[str, Any],
        parsed_command: dict[str, Any] | Any,
    ) -> dict[str, Any]:
        normalized = self._normalize_command(parsed_command)
        command = self.store.record_command(
            source_type=str(envelope["source_type"]),
            sender=str(envelope["sender"]),
            request_id=str(envelope["request_id"]),
            message_id=str(envelope["message_id"]),
            parsed_command=normalized.raw,
        )
        canonical = self._normalize_command(command.parsed_command)
        if command.status in TERMINAL_COMMAND_STATUSES:
            return command.result_summary or {"status": command.status}
        if not self.store.claim_command(command.command_id):
            current = self.store.get_command(command.command_id)
            if current.status in TERMINAL_COMMAND_STATUSES:
                return current.result_summary or {"status": current.status}
            return {"status": current.status, "command_id": current.command_id}

        try:
            self._inline_delivery_targets[command.command_id] = (
                str(envelope["sender"]),
                str(envelope["request_id"]),
                f"{self.config.subject_prefix} report {canonical.command}",
            )
            with self._command_scope(command.command_id):
                result = self.handle(canonical.raw)
        except Exception as exc:
            current = self.store.get_command(command.command_id)
            if current.status in TERMINAL_COMMAND_STATUSES:
                return current.result_summary or {"status": current.status}
            if str(exc) == "recovery_required":
                recovery_result = {"status": "recovery_required", "error": "recovery_required"}
                self.store.mark_command_finished(
                    command.command_id,
                    status="failed",
                    result_summary=recovery_result,
                    decision_reason="recovery_required",
                )
                return recovery_result
            rejection = {"status": "rejected", "error": str(exc)}
            self.store.mark_command_finished(
                command.command_id,
                status="rejected",
                result_summary=rejection,
                decision_reason=str(exc),
            )
            return rejection
        finally:
            self._inline_delivery_targets.pop(command.command_id, None)

        if not self._result_has_live_execution(result):
            current = self.store.get_command(command.command_id)
            if current.status not in TERMINAL_COMMAND_STATUSES:
                self.store.mark_command_finished(
                    command.command_id,
                    status="succeeded",
                    result_summary=result,
                )
        return result

    def finalize_execution(self, execution: Any, outcome: dict[str, Any] | Any) -> tuple[dict[str, Any], Any]:
        execution_ref = self._execution_ref_from_any(execution)
        current_execution = self.store.get_execution(execution_ref.execution_id)
        if current_execution.ended_at is None:
            current_execution = self.store.finish_execution(
                execution_ref.execution_id,
                self._outcome_to_dict(outcome),
            )
        if current_execution.report_payload is None:
            report = self._report_to_dict(
                self.reporting.final_or_fallback(
                    execution=execution_ref,
                    outcome=outcome,
                    last_message_path=execution_ref.last_message_path,
                )
            )
            self.store.attach_report(execution_ref.execution_id, report)
            current_execution = self.store.get_execution(execution_ref.execution_id)
        else:
            report = current_execution.report_payload
        command = self.store.get_command(current_execution.command_id)
        if command.status not in TERMINAL_COMMAND_STATUSES:
            self.store.mark_command_finished(
                command.command_id,
                status="succeeded",
                result_summary={"status": "succeeded", "final_report": report},
            )
            command = self.store.get_command(command.command_id)
        self.store.clear_lock(expected_execution_id=execution_ref.execution_id)
        return report, command

    def resolve_followup_target(self, parsed_command: dict[str, Any] | Any) -> Session:
        command = self._normalize_command(parsed_command)
        if command.command in {"resume", "query", "force-resume"} and command.cwd:
            raise ValueError("explicit cwd is not allowed for follow-up commands")
        if command.command == "run" and command.session_id:
            raise ValueError("run cannot accept session")

        if command.session_id:
            session = self.store.get_session(command.session_id)
            if command.task_name:
                session_task_name, _ = self._task_name_and_cwd_for_session(session)
                if session_task_name != command.task_name:
                    raise ValueError("session/task mismatch")
            return session

        if command.task_name:
            latest = self.store.get_latest_session_for_task(
                command.task_name, include_archived=True
            )
            if latest:
                return latest
            raise ControllerError("no session available")

        current_task = self.store.get_current_task()
        if current_task:
            latest = self.store.get_latest_session_for_task(
                current_task.name, include_archived=True
            )
            if latest:
                return latest
        raise ControllerError("no session available")

    def _status(self) -> dict[str, Any]:
        lock = self.store.get_runtime_lock()
        current_task = self.store.get_current_task()
        active_cwd: str | None = None
        if lock.active_session_id:
            try:
                active_cwd = self.store.get_session(lock.active_session_id).cwd
            except ValueError:
                active_cwd = None
        if active_cwd is None and current_task is not None:
            active_cwd = current_task.cwd
        return {
            "lock_state": lock.lock_state,
            "busy": lock.lock_state != "idle",
            "active_execution_id": lock.active_execution_id,
            "active_session_id": lock.active_session_id,
            "active_command_id": lock.active_command_id,
            "current_task": current_task.name if current_task else None,
            "cwd": active_cwd,
        }

    def _help(self) -> dict[str, Any]:
        command_block = {
            "start": ENVELOPE_START,
            "end": ENVELOPE_END,
            "required_fields": ["request-id", "cmd", "token"],
            "optional_fields": ["task", "cwd", "session", "prompt"],
        }
        example_lines = [
            f"subject: {self.config.subject_prefix} status",
            ENVELOPE_START,
            "request-id: req-001",
            "cmd: status",
            "token: <shared-secret>",
            ENVELOPE_END,
        ]
        return {
            "subject_prefix": self.config.subject_prefix,
            "commands": list(REMOTE_COMMANDS),
            "command_envelope": command_block,
            "notes": [
                "Subject must contain the configured prefix.",
                "Only messages with a top-level command envelope are processed.",
                "run starts a new session; resume/query continue an existing one.",
                "force-run and force-resume preempt the active execution.",
            ],
            "examples": {
                "status": "\n".join(example_lines),
                "run": "\n".join(
                    [
                        f"subject: {self.config.subject_prefix} run",
                        ENVELOPE_START,
                        "request-id: req-002",
                        "cmd: run",
                        "task: mail-controller",
                        "cwd: /abs/path/to/repo",
                        "token: <shared-secret>",
                        "prompt:",
                        "summarize the current repo state",
                        ENVELOPE_END,
                    ]
                ),
            },
        }

    def _list_sessions(self) -> dict[str, Any]:
        sessions = self.store.list_sessions()
        payload = []
        for session in sessions:
            task_name, _ = self._task_name_and_cwd_for_session(session)
            payload.append(
                {
                    "session_id": session.session_id,
                    "task": task_name,
                    "cwd": session.cwd,
                    "archived": session.archived,
                }
            )
        return {"sessions": payload}

    def _list_tasks(self) -> dict[str, Any]:
        tasks = self.store.list_tasks()
        return {"tasks": [{"task": task.name, "cwd": task.cwd} for task in tasks]}

    def _require_idle_or_recoverable(self, command: _ParsedCommand) -> None:
        if command.command in {"help", "status", "list-sessions", "list-tasks", "recover"}:
            return
        self._reconcile_stale_lock()
        lock = self.store.get_runtime_lock()
        if lock.lock_state not in VISIBLE_LOCK_STATES:
            raise RuntimeError("recovery_required")
        if lock.lock_state == "lost":
            raise RuntimeError("recovery_required")
        if lock.lock_state in {"running", "interrupting", "handoff"} and (
            command.command in BUSY_REJECT_COMMANDS
        ):
            raise ControllerBusyError("busy")

    def _resolve_run_target(self, command: _ParsedCommand) -> tuple[Any, str, bool]:
        if command.session_id:
            raise ValueError("run cannot accept session")
        if command.task_name:
            task = self.store.find_task(command.task_name)
            if task is None:
                if not command.cwd:
                    raise ValueError("new task requires both task and cwd")
                task, created = self.store.create_task_if_missing(command.task_name, command.cwd)
                return task, command.cwd, created
            return task, command.cwd or task.cwd, False

        current_task = self.store.get_current_task()
        if current_task is None:
            raise ValueError("run requires task or current task")
        return current_task, command.cwd or current_task.cwd, False

    def _validate_run_target(self, command: _ParsedCommand) -> None:
        if command.session_id:
            raise ValueError("run cannot accept session")
        if command.task_name:
            task = self.store.find_task(command.task_name)
            if task is None and not command.cwd:
                raise ValueError("new task requires both task and cwd")
            return
        if self.store.get_current_task() is None:
            raise ValueError("run requires task or current task")

    def _switch_defaults(self, command: _ParsedCommand) -> dict[str, Any]:
        if not command.task_name and not command.cwd:
            raise ValueError("switch requires task, cwd, or both")
        if command.task_name and command.cwd:
            task = self.store.find_task(command.task_name)
            if task is None:
                task = self.store.create_task(command.task_name, command.cwd)
            else:
                self.store.update_task_cwd(task.name, command.cwd)
            self.store.set_current_task(task.name)
            return {"task": task.name, "cwd": command.cwd}
        if command.task_name:
            self.store.set_current_task(command.task_name)
            return {
                "task": command.task_name,
                "cwd": self.store.get_task(command.task_name).cwd,
            }
        current_task = self.store.get_current_task()
        if current_task is None:
            raise ValueError("cwd-only switch requires an existing current task")
        self.store.update_task_cwd(current_task.name, command.cwd or current_task.cwd)
        return {"task": current_task.name, "cwd": command.cwd}

    def _archive_session(self, command: _ParsedCommand) -> dict[str, Any]:
        if not command.session_id:
            raise ValueError("archive-session requires explicit session")
        self.store.archive_session(command.session_id)
        return {"status": "archived", "session_id": command.session_id}

    def _start_run(self, command: _ParsedCommand) -> dict[str, Any]:
        task, resolved_cwd, created_new_task = self._resolve_run_target(command)
        adopt_task_cwd_on_success = created_new_task or (
            bool(command.cwd)
            and self.store.get_latest_session_for_task(task.name, include_archived=True) is None
        )
        session = self.store.create_new_session_for_run(task_name=task.name, cwd=resolved_cwd)
        return self._start_execution_for_session(
            session=session,
            command=command,
            ownership_mode="standard",
            update_current=True,
            handoff_from_execution_id=None,
            delete_session_on_claim_failure=True,
            delete_task_name_on_claim_failure=task.name if created_new_task else None,
            adopt_task_cwd_on_success=adopt_task_cwd_on_success,
        )

    def _handle_resume(self, command: _ParsedCommand) -> dict[str, Any]:
        session = self.resolve_followup_target(command.raw)
        self.store.unarchive_session(session.session_id)
        return self._resume_existing_session(
            session=session,
            command=command,
            update_current=True,
            ownership_mode="standard",
            handoff_from_execution_id=None,
            delete_session_on_claim_failure=False,
            delete_task_name_on_claim_failure=None,
            adopt_task_cwd_on_success=False,
        )

    def _handle_query(self, command: _ParsedCommand) -> dict[str, Any]:
        session = self.resolve_followup_target(command.raw)
        return self._resume_existing_session(
            session=session,
            command=command,
            update_current=False,
            ownership_mode="standard",
            handoff_from_execution_id=None,
            delete_session_on_claim_failure=False,
            delete_task_name_on_claim_failure=None,
            adopt_task_cwd_on_success=False,
        )

    def _handle_force_run(self, command: _ParsedCommand) -> dict[str, Any]:
        self._reconcile_stale_lock()
        self._validate_run_target(command)
        interrupted = self._interrupt_active_if_needed(for_handoff=True)
        try:
            task, resolved_cwd, created_new_task = self._resolve_run_target(command)
            adopt_task_cwd_on_success = created_new_task or (
                bool(command.cwd)
                and self.store.get_latest_session_for_task(task.name, include_archived=True) is None
            )
            session = self.store.create_new_session_for_run(task_name=task.name, cwd=resolved_cwd)
            self.store.set_lock_state(
                active_execution_id=interrupted["execution_id"] if interrupted else None,
                lock_state="handoff",
            )
            successor = self._start_execution_for_session(
                session=session,
                command=command,
                ownership_mode="handoff",
                update_current=True,
                handoff_from_execution_id=interrupted["execution_id"] if interrupted else None,
                delete_session_on_claim_failure=True,
                delete_task_name_on_claim_failure=task.name if created_new_task else None,
                adopt_task_cwd_on_success=adopt_task_cwd_on_success,
            )
            return successor
        except Exception:
            lock = self.store.get_runtime_lock()
            expected_execution_id = interrupted["execution_id"] if interrupted else None
            if lock.lock_state == "handoff" and lock.active_execution_id == expected_execution_id:
                self.store.clear_lock(expected_execution_id=expected_execution_id)
            raise

    def _handle_force_resume(self, command: _ParsedCommand) -> dict[str, Any]:
        self._reconcile_stale_lock()
        session = self.resolve_followup_target(command.raw)
        interrupted = self._interrupt_active_if_needed(for_handoff=True)
        try:
            self.store.unarchive_session(session.session_id)
            self.store.set_lock_state(
                active_execution_id=interrupted["execution_id"] if interrupted else None,
                lock_state="handoff",
            )
            successor = self._resume_existing_session(
                session=session,
                command=command,
                update_current=True,
                ownership_mode="handoff",
                handoff_from_execution_id=interrupted["execution_id"] if interrupted else None,
                delete_session_on_claim_failure=False,
                delete_task_name_on_claim_failure=None,
                adopt_task_cwd_on_success=False,
            )
            return successor
        except Exception:
            lock = self.store.get_runtime_lock()
            expected_execution_id = interrupted["execution_id"] if interrupted else None
            if lock.lock_state == "handoff" and lock.active_execution_id == expected_execution_id:
                self.store.clear_lock(expected_execution_id=expected_execution_id)
            raise

    def _handle_recover(self) -> dict[str, Any]:
        execution = self._active_execution_ref()
        lock = self.store.get_runtime_lock()
        if execution is None:
            if lock.active_execution_id is not None:
                raise RuntimeError("recovery_required")
            self.store.clear_lock(expected_execution_id=None)
            return {"lock_state": "idle"}

        if execution.state == "starting" or execution.pid is None or execution.process_group_id is None:
            if lock.lock_state == "lost":
                raise RuntimeError("recovery_required")
            if self._starting_execution_is_stale(execution):
                refreshed_execution = self._refresh_execution_ref(execution.execution_id)
                refreshed_lock = self.store.get_runtime_lock()
                if (
                    refreshed_lock.active_execution_id != execution.execution_id
                    or refreshed_execution.state != "starting"
                    or refreshed_execution.pid is not None
                    or refreshed_execution.process_group_id is not None
                ):
                    execution = refreshed_execution
                else:
                    return self._recover_and_clear(refreshed_execution, reason="startup_missing")
            if execution.state == "starting" or execution.pid is None or execution.process_group_id is None:
                raise ControllerBusyError("busy")
        if not self.runner.process_is_alive(execution):
            return self._recover_and_clear(execution, reason="process_missing")
        if self.runner.kill_orphan(execution):
            return self._recover_and_clear(execution, reason="process_killed")
        self.store.set_lock_state(active_execution_id=execution.execution_id, lock_state="lost")
        raise RuntimeError("recovery_required")

    def _recover_and_clear(self, execution: _ExecutionRef, *, reason: str) -> dict[str, Any]:
        report = self._report_to_dict(
            self.reporting.build_recovery_report(execution, reason=reason)
        )
        self.store.finish_execution(execution.execution_id, {"exit_reason": "recovered"})
        delivery_target = self._current_inline_delivery_target()
        self.store.attach_report(
            execution.execution_id,
            report,
            delivery_status="inline_pending" if delivery_target else None,
            delivery_to=delivery_target[0] if delivery_target else None,
            delivery_request_id=delivery_target[1] if delivery_target else None,
            delivery_subject=delivery_target[2] if delivery_target else None,
        )
        self._mark_command_terminal_with_report(
            execution.command_id,
            report=report,
            status="failed",
            decision_reason=reason,
        )
        self.store.clear_lock(expected_execution_id=execution.execution_id)
        return {
            "execution_id": execution.execution_id,
            "lock_state": "idle",
            "recovered": True,
            "final_report": report,
        }

    def _reconcile_stale_lock(self) -> None:
        lock = self.store.get_runtime_lock()
        if lock.lock_state not in VISIBLE_LOCK_STATES:
            raise RuntimeError("recovery_required")
        if lock.lock_state == "lost":
            raise RuntimeError("recovery_required")
        if lock.lock_state != "running":
            return
        execution = self._active_execution_ref()
        if execution is None:
            return
        if execution.pid is None or execution.process_group_id is None:
            return
        if self.runner.process_is_alive(execution):
            return
        report = self._report_to_dict(
            self.reporting.build_recovery_report(
                execution,
                reason="stale_running_lock",
            )
        )
        self.store.finish_execution(execution.execution_id, {"exit_reason": "recovered"})
        self.store.attach_report(execution.execution_id, report)
        self._mark_command_terminal_with_report(
            execution.command_id,
            report=report,
            status="failed",
            decision_reason="stale_running_lock",
        )
        self.store.clear_lock(expected_execution_id=execution.execution_id)

    def _interrupt_active_if_needed(self, *, for_handoff: bool) -> dict[str, Any]:
        execution = self._active_execution_ref()
        if execution is None:
            lock = self.store.get_runtime_lock()
            if for_handoff and lock.active_execution_id is not None:
                raise RuntimeError("recovery_required")
            if for_handoff:
                return {}
            return {"status": "idle", "lock_state": "idle"}
        if execution.state == "starting" or execution.pid is None or execution.process_group_id is None:
            raise ControllerBusyError("busy")
        self.store.set_lock_state(
            active_execution_id=execution.execution_id,
            lock_state="interrupting",
        )
        outcome = self.runner.interrupt(
            execution,
            self.config.interrupt_grace_seconds,
            self.config.interrupt_hard_stop_seconds,
        )
        outcome_dict = {"exit_reason": getattr(outcome, "exit_reason", "lost")}
        if outcome_dict["exit_reason"] == "lost":
            report = self._report_to_dict(
                self.reporting.build_fallback_report(
                    execution_status="lost",
                    current_task=execution.task_name,
                    current_session=execution.session_id,
                    cwd=execution.cwd,
                    last_known_action="interrupt failed",
                )
            )
            self.store.finish_execution(execution.execution_id, outcome_dict)
            self.store.attach_report(execution.execution_id, report)
            self.store.set_lock_state(
                active_execution_id=execution.execution_id,
                lock_state="lost",
            )
            raise RuntimeError("recovery_required")

        report = self._report_to_dict(
            self.reporting.final_or_fallback(
                execution=execution,
                outcome=outcome,
                last_message_path=execution.last_message_path,
            )
        )
        self.store.finish_execution(execution.execution_id, outcome_dict)
        delivery_target = self._current_inline_delivery_target()
        self.store.attach_report(
            execution.execution_id,
            report,
            delivery_status="inline_pending" if (delivery_target and not for_handoff) else None,
            delivery_to=delivery_target[0] if delivery_target else None,
            delivery_request_id=delivery_target[1] if delivery_target else None,
            delivery_subject=delivery_target[2] if delivery_target else None,
        )
        self._mark_command_terminal_with_report(
            execution.command_id,
            report=report,
            status="failed",
            decision_reason=outcome_dict["exit_reason"],
        )
        if not for_handoff:
            self.store.clear_lock(expected_execution_id=execution.execution_id)
        return {"execution_id": execution.execution_id, "final_report": report}

    def _start_execution_for_session(
        self,
        *,
        session: Session,
        command: _ParsedCommand,
        ownership_mode: str,
        update_current: bool,
        handoff_from_execution_id: str | None,
        delete_session_on_claim_failure: bool,
        delete_task_name_on_claim_failure: str | None,
        adopt_task_cwd_on_success: bool,
    ) -> dict[str, Any]:
        task_name, _ = self._task_name_and_cwd_for_session(session)
        context_paths = self._prepare_bootstrap_artifacts(
            command=command,
            task_name=task_name,
            session=session,
        )
        execution = self.store.create_execution(
            self._ensure_command_id(command),
            session.session_id,
            state="starting",
        )
        output_path = self._output_path_for_execution(session.session_id, execution.execution_id)
        self._set_execution_last_message_path(execution.execution_id, output_path)
        self._claim_execution_lock(
            execution_id=execution.execution_id,
            session_id=session.session_id,
            ownership_mode=ownership_mode,
            handoff_from_execution_id=handoff_from_execution_id,
            delete_session_on_claim_failure=delete_session_on_claim_failure,
            delete_task_name_on_claim_failure=delete_task_name_on_claim_failure,
        )

        try:
            started = self.runner.start(
                execution=execution,
                session=session,
                prompt=self._build_prompt(command, context_paths),
                schema_path=self.bootstrap.schema_path(),
                output_path=output_path,
            )
        except Exception as exc:
            self._persist_start_failure(
                execution_id=execution.execution_id,
                task_name=task_name,
                session_id=session.session_id,
                cwd=session.cwd,
                error=f"runner start failed: {exc}",
            )
            raise

        if not getattr(started, "started", False):
            self._persist_start_failure(
                execution_id=execution.execution_id,
                task_name=task_name,
                session_id=session.session_id,
                cwd=session.cwd,
                error="successor_start_failed",
            )
            raise RuntimeError("successor_start_failed")

        self._bind_started_execution_identity(
            execution_id=execution.execution_id,
            started=started,
            task_name=task_name,
            session_id=session.session_id,
            cwd=session.cwd,
        )
        self._finalize_started_session_metadata(
            session_id=session.session_id,
            started=started,
            update_current=update_current,
        )
        if adopt_task_cwd_on_success:
            self.store.update_task_cwd(task_name, session.cwd)
        return {
            "status": "started",
            "execution_id": execution.execution_id,
            "session_id": session.session_id,
        }

    def _resume_existing_session(
        self,
        *,
        session: Session,
        command: _ParsedCommand,
        update_current: bool,
        ownership_mode: str,
        handoff_from_execution_id: str | None,
        delete_session_on_claim_failure: bool,
        delete_task_name_on_claim_failure: str | None,
        adopt_task_cwd_on_success: bool,
    ) -> dict[str, Any]:
        task_name, _ = self._task_name_and_cwd_for_session(session)
        context_paths = self._prepare_bootstrap_artifacts(
            command=command,
            task_name=task_name,
            session=session,
        )
        execution = self.store.create_execution(
            self._ensure_command_id(command),
            session.session_id,
            state="starting",
        )
        output_path = self._output_path_for_execution(session.session_id, execution.execution_id)
        self._set_execution_last_message_path(execution.execution_id, output_path)
        self._claim_execution_lock(
            execution_id=execution.execution_id,
            session_id=session.session_id,
            ownership_mode=ownership_mode,
            handoff_from_execution_id=handoff_from_execution_id,
            delete_session_on_claim_failure=delete_session_on_claim_failure,
            delete_task_name_on_claim_failure=delete_task_name_on_claim_failure,
        )

        try:
            started = self.runner.resume(
                execution=execution,
                session=session,
                prompt=self._build_prompt(command, context_paths),
                output_path=output_path,
            )
        except Exception as exc:
            self._persist_start_failure(
                execution_id=execution.execution_id,
                task_name=task_name,
                session_id=session.session_id,
                cwd=session.cwd,
                error=f"runner resume failed: {exc}",
            )
            raise

        if not getattr(started, "started", False):
            self._persist_start_failure(
                execution_id=execution.execution_id,
                task_name=task_name,
                session_id=session.session_id,
                cwd=session.cwd,
                error="successor_start_failed",
            )
            raise RuntimeError("successor_start_failed")

        self._bind_started_execution_identity(
            execution_id=execution.execution_id,
            started=started,
            task_name=task_name,
            session_id=session.session_id,
            cwd=session.cwd,
        )
        self._finalize_started_session_metadata(
            session_id=session.session_id,
            started=started,
            update_current=update_current,
            default_thread_id=str(
                getattr(session, "codex_thread_id", "") or getattr(session, "session_id", "")
            ),
        )
        if adopt_task_cwd_on_success:
            self.store.update_task_cwd(task_name, session.cwd)
        return {
            "status": "resumed",
            "execution_id": execution.execution_id,
            "session_id": session.session_id,
        }

    def _persist_start_failure(
        self,
        *,
        execution_id: str,
        task_name: str,
        session_id: str,
        cwd: str,
        error: str,
    ) -> None:
        report = self._report_to_dict(
            self.reporting.build_fallback_report(
                execution_status="failed",
                current_task=task_name,
                current_session=session_id,
                cwd=cwd,
                last_known_action=error,
            )
        )
        self.store.finish_execution(execution_id, {"exit_reason": "failed"})
        self.store.attach_report(execution_id, report)
        command = self.store.get_command(self.store.get_execution(execution_id).command_id)
        if command.status not in TERMINAL_COMMAND_STATUSES:
            self.store.mark_command_finished(
                command.command_id,
                status="failed",
                result_summary={"status": "failed", "error": error, "final_report": report},
                decision_reason=error,
            )
        self.store.clear_lock(expected_execution_id=execution_id)

    def _prepare_bootstrap_artifacts(
        self,
        *,
        command: _ParsedCommand,
        task_name: str,
        session: Session,
    ) -> ExecutionContextPaths:
        self.bootstrap.verify_skill_installed(
            self.config.codex_skill_dir,
            "mail-controller-execution",
        )
        return self.context.write_execution_context(
            self._session_runtime_dir(session.session_id),
            {
                "command": command.command,
                "task": task_name,
                "session": session.session_id,
                "cwd": session.cwd,
                "mode": "controller-driven",
                "risk_flags": self._risk_flags_for_command(command.command),
                "report_schema_path": str(self.bootstrap.schema_path()),
            },
        )

    def _build_prompt(
        self,
        command: _ParsedCommand,
        paths: ExecutionContextPaths,
    ) -> str:
        preamble = self.bootstrap.build_bootstrap_prompt(
            skill_name="mail-controller-execution",
            execution_context_path=paths.execution_context_path,
            task_context_path=paths.task_context_path,
            checkpoint_path=paths.checkpoint_path,
        )
        if command.prompt:
            return f"{preamble}\n\n{command.prompt}"
        return preamble

    def _output_path_for_execution(self, session_id: str, execution_id: str) -> Path:
        runtime_dir = self._session_runtime_dir(session_id)
        runtime_dir.mkdir(parents=True, exist_ok=True)
        return runtime_dir / f"last_message-{execution_id}.json"

    def _session_runtime_dir(self, session_id: str) -> Path:
        return Path(self.config.runtime_dir) / session_id

    def _set_execution_last_message_path(self, execution_id: str, path: Path) -> None:
        with self.store._connect() as conn:  # type: ignore[attr-defined]
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "UPDATE executions SET last_message_path = ? WHERE execution_id = ?",
                (str(path), execution_id),
            )

    def _active_execution_ref(self) -> _ExecutionRef | None:
        execution = self.store.get_active_execution()
        if execution is None:
            return None
        return self._execution_ref_from_any(execution)

    def _execution_ref_from_any(self, execution: Any) -> _ExecutionRef:
        execution_id = str(getattr(execution, "execution_id"))
        command_id = str(getattr(execution, "command_id"))
        session_id = str(getattr(execution, "session_id"))
        session = self.store.get_session(execution.session_id)
        task_name, _ = self._task_name_and_cwd_for_session(session)
        if execution.last_message_path:
            last_message_path = Path(execution.last_message_path)
        else:
            last_message_path = self._output_path_for_execution(session.session_id, execution_id)
        return _ExecutionRef(
            execution_id=execution_id,
            command_id=command_id,
            session_id=session_id,
            task_name=task_name,
            cwd=session.cwd,
            state=str(getattr(execution, "state", "running")),
            pid=getattr(execution, "pid", None),
            process_group_id=getattr(execution, "process_group_id", None),
            last_message_path=last_message_path,
        )

    def _refresh_execution_ref(self, execution_id: str) -> _ExecutionRef:
        return self._execution_ref_from_any(self.store.get_execution(execution_id))

    def _starting_execution_is_stale(self, execution: _ExecutionRef) -> bool:
        if execution.state != "starting":
            return False
        try:
            started_at_raw = str(self.store.get_execution(execution.execution_id).started_at)
            started_at = datetime.fromisoformat(started_at_raw)
        except (ValueError, TypeError):
            return True
        return (datetime.now(timezone.utc) - started_at).total_seconds() >= STARTING_RECOVERY_GRACE_SECONDS

    def _bind_started_execution_identity(
        self,
        *,
        execution_id: str,
        started: Any,
        task_name: str,
        session_id: str,
        cwd: str,
    ) -> None:
        try:
            pid = int(getattr(started, "pid"))
            process_group_id = int(getattr(started, "process_group_id"))
            self.store.bind_process_identity(execution_id, pid, process_group_id)
        except Exception as exc:
            if not self._abort_started_process(started):
                self.store.set_lock_state(
                    active_execution_id=execution_id,
                    lock_state="lost",
                )
                raise RuntimeError("recovery_required") from exc
            self._persist_start_failure(
                execution_id=execution_id,
                task_name=task_name,
                session_id=session_id,
                cwd=cwd,
                error=f"runner identity binding failed: {exc}",
            )
            raise RuntimeError("successor_start_failed") from exc

    def _finalize_started_session_metadata(
        self,
        *,
        session_id: str,
        started: Any,
        update_current: bool,
        default_thread_id: str = "",
    ) -> None:
        if update_current:
            try:
                self.store.mark_session_current(session_id)
            except sqlite3.Error:
                pass
        try:
            thread_id = self.runner.capture_thread_id(started, default=default_thread_id)
        except Exception:
            thread_id = default_thread_id
        if not thread_id:
            return
        try:
            self.store.bind_codex_thread_id(session_id, thread_id)
        except sqlite3.Error:
            pass

    def _abort_started_process(self, started: Any) -> bool:
        try:
            pid = int(getattr(started, "pid"))
            process_group_id = int(getattr(started, "process_group_id"))
        except Exception:
            return False
        if pid <= 0 or process_group_id <= 0:
            return False
        try:
            outcome = self.runner.interrupt(
                started,
                0.0,
                self.config.interrupt_hard_stop_seconds,
            )
        except Exception:
            return False
        return getattr(outcome, "exit_reason", "lost") != "lost"

    def _mark_command_terminal_with_report(
        self,
        command_id: str,
        *,
        report: dict[str, Any],
        status: str,
        decision_reason: str = "",
    ) -> None:
        command = self.store.get_command(command_id)
        if command.status in TERMINAL_COMMAND_STATUSES:
            return
        self.store.mark_command_finished(
            command_id,
            status=status,
            result_summary={"status": status, "final_report": report},
            decision_reason=decision_reason,
        )

    def _claim_execution_lock(
        self,
        *,
        execution_id: str,
        session_id: str,
        ownership_mode: str,
        handoff_from_execution_id: str | None,
        delete_session_on_claim_failure: bool,
        delete_task_name_on_claim_failure: str | None,
    ) -> None:
        if ownership_mode == "standard":
            claimed = self.store.transfer_lock_to(
                execution_id,
                lock_state="running",
                expected_lock_state="idle",
                expected_previous_execution_id=None,
            )
            if claimed:
                return
            self.store.delete_execution(execution_id)
            if delete_session_on_claim_failure:
                self.store.delete_session(session_id)
            if delete_task_name_on_claim_failure:
                self.store.delete_task_if_unused(delete_task_name_on_claim_failure)
            self._finalize_transient_command_failure("rejected", "busy")
            raise ControllerBusyError("busy")
        if ownership_mode == "handoff":
            claimed = self.store.transfer_lock_to(
                execution_id,
                lock_state="running",
                expected_lock_state="handoff",
                expected_previous_execution_id=handoff_from_execution_id,
            )
            if claimed:
                return
            self.store.delete_execution(execution_id)
            if delete_session_on_claim_failure:
                self.store.delete_session(session_id)
            if delete_task_name_on_claim_failure:
                self.store.delete_task_if_unused(delete_task_name_on_claim_failure)
            self._finalize_transient_command_failure("failed", "recovery_required")
            raise RuntimeError("recovery_required")
        raise RuntimeError(f"unknown ownership mode: {ownership_mode}")

    def _finalize_transient_command_failure(self, status: str, error: str) -> None:
        if self._active_command_id is not None:
            return
        if not self._transient_command_id:
            return
        command = self.store.get_command(self._transient_command_id)
        if command.status in TERMINAL_COMMAND_STATUSES:
            return
        self.store.mark_command_finished(
            command.command_id,
            status=status,
            result_summary={"status": status, "error": error},
            decision_reason=error,
        )

    def _current_inline_delivery_target(self) -> tuple[str, str, str] | None:
        if self._active_command_id is None:
            return None
        return self._inline_delivery_targets.get(self._active_command_id)

    def _task_name_and_cwd_for_session(self, session: Session) -> tuple[str, str]:
        with self.store._connect() as conn:  # type: ignore[attr-defined]
            row = conn.execute(
                "SELECT name, cwd FROM tasks WHERE task_id = ?",
                (session.task_id,),
            ).fetchone()
        if row is None:
            raise sqlite3.IntegrityError(f"task not found for session: {session.session_id}")
        return str(row["name"]), str(row["cwd"])

    def _ensure_command_id(self, command: _ParsedCommand) -> str:
        if self._active_command_id:
            return self._active_command_id
        if self._transient_command_id:
            return self._transient_command_id
        synthesized = self.store.record_command(
            source_type="controller",
            sender="controller",
            request_id=uuid4().hex,
            message_id=uuid4().hex,
            parsed_command=command.raw,
        )
        self.store.claim_command(synthesized.command_id)
        self._transient_command_id = synthesized.command_id
        return synthesized.command_id

    @contextmanager
    def _command_scope(self, command_id: str) -> Iterator[None]:
        previous = self._active_command_id
        self._active_command_id = command_id
        try:
            yield
        finally:
            self._active_command_id = previous

    def _normalize_command(self, parsed_command: dict[str, Any] | Any) -> _ParsedCommand:
        if isinstance(parsed_command, _ParsedCommand):
            return parsed_command
        if isinstance(parsed_command, dict):
            command = str(parsed_command.get("cmd") or parsed_command.get("command") or "").strip()
            if not command:
                raise ValueError("cmd is required")
            return _ParsedCommand(
                command=command,
                task_name=self._optional_string(parsed_command.get("task")),
                cwd=self._optional_string(parsed_command.get("cwd")),
                session_id=self._optional_string(parsed_command.get("session")),
                prompt=self._optional_string(parsed_command.get("prompt")) or "",
                raw={
                    "cmd": command,
                    **(
                        {"task": self._optional_string(parsed_command.get("task"))}
                        if self._optional_string(parsed_command.get("task"))
                        else {}
                    ),
                    **(
                        {"cwd": self._optional_string(parsed_command.get("cwd"))}
                        if self._optional_string(parsed_command.get("cwd"))
                        else {}
                    ),
                    **(
                        {"session": self._optional_string(parsed_command.get("session"))}
                        if self._optional_string(parsed_command.get("session"))
                        else {}
                    ),
                    **(
                        {"prompt": self._optional_string(parsed_command.get("prompt"))}
                        if self._optional_string(parsed_command.get("prompt"))
                        else {}
                    ),
                },
            )
        command = str(getattr(parsed_command, "command", "")).strip()
        if not command:
            raise ValueError("cmd is required")
        task_name = self._optional_string(getattr(parsed_command, "task_name", None))
        cwd = self._optional_string(getattr(parsed_command, "cwd", None))
        session_id = self._optional_string(getattr(parsed_command, "session_id", None))
        prompt = self._optional_string(getattr(parsed_command, "prompt", "")) or ""
        raw = {"cmd": command}
        if task_name:
            raw["task"] = task_name
        if cwd:
            raw["cwd"] = cwd
        if session_id:
            raw["session"] = session_id
        if prompt:
            raw["prompt"] = prompt
        return _ParsedCommand(
            command=command,
            task_name=task_name,
            cwd=cwd,
            session_id=session_id,
            prompt=prompt,
            raw=raw,
        )

    @staticmethod
    def _optional_string(value: Any) -> str | None:
        if value is None:
            return None
        text = str(value).strip()
        return text or None

    @staticmethod
    def _outcome_to_dict(outcome: dict[str, Any] | Any) -> dict[str, Any]:
        if isinstance(outcome, dict):
            return outcome
        exit_reason = getattr(outcome, "exit_reason", "failed")
        state = getattr(outcome, "state", "ended")
        return {"exit_reason": exit_reason, "state": state}

    @staticmethod
    def _risk_flags_for_command(command_name: str) -> list[str]:
        flags = ["remote", "mail"]
        if command_name in {"resume", "query", "force-resume"}:
            flags.append("follow-up")
        return flags

    @staticmethod
    def _result_has_live_execution(result: dict[str, Any]) -> bool:
        if "final_report" in result:
            return False
        return bool(result.get("execution_id"))

    @staticmethod
    def _report_to_dict(report: Any) -> dict[str, Any]:
        if isinstance(report, dict):
            return report
        if is_dataclass(report):
            return asdict(report)
        raise TypeError("report must be dict or dataclass")
