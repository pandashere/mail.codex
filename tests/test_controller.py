from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3

import pytest

from mail_controller.controller import Controller, ControllerBusyError, ControllerError
from tests.fakes import (
    FakeBootstrap,
    FakeRunner,
    make_config,
    make_store,
    seed_active_execution,
)


def _controller(tmp_path, *, runner: FakeRunner | None = None, bootstrap: FakeBootstrap | None = None) -> Controller:
    return Controller(
        store=make_store(tmp_path),
        runner=runner or FakeRunner(),
        config=make_config(tmp_path),
        bootstrap=bootstrap or FakeBootstrap(),
    )


def test_run_rejects_session_and_always_creates_new_session(tmp_path):
    controller = _controller(tmp_path)
    with pytest.raises(ValueError):
        controller.handle(
            {"cmd": "run", "task": "task-a", "cwd": "/tmp/task-a", "session": "session-a", "prompt": "do work"}
        )


def test_run_resolves_cwd_without_mutating_existing_task(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    controller = Controller(store=store, runner=FakeRunner(), config=make_config(tmp_path))

    first = controller.handle({"cmd": "run", "task": "task-a", "prompt": "do work"})
    assert store.get_session(first["session_id"]).cwd == "/tmp/task-a"
    assert store.get_task("task-a").cwd == "/tmp/task-a"
    store.clear_lock()

    second = controller.handle({"cmd": "run", "task": "task-a", "cwd": "/tmp/override", "prompt": "do work"})
    assert store.get_session(second["session_id"]).cwd == "/tmp/override"
    assert store.get_task("task-a").cwd == "/tmp/task-a"


def test_run_creates_new_task_only_when_task_and_cwd_are_both_supplied(tmp_path):
    store = make_store(tmp_path)
    controller = Controller(store=store, runner=FakeRunner(), config=make_config(tmp_path))

    with pytest.raises(ValueError):
        controller.handle({"cmd": "run", "task": "new-task", "prompt": "do work"})

    controller.handle({"cmd": "run", "task": "new-task", "cwd": "/tmp/new-task", "prompt": "do work"})
    assert store.get_task("new-task").cwd == "/tmp/new-task"


def test_busy_gate_rejects_resume_query_and_switch(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    store.create_session("session-a", "task-a", "/tmp/task-a")
    seed_active_execution(store, request_id="req-busy", lock_state="running")
    controller = Controller(store=store, runner=FakeRunner(), config=make_config(tmp_path))

    with pytest.raises(ControllerBusyError):
        controller.handle({"cmd": "resume", "session": "session-a", "prompt": "continue"})
    with pytest.raises(ControllerBusyError):
        controller.handle({"cmd": "query", "session": "session-a", "prompt": "status?"})
    with pytest.raises(ControllerBusyError):
        controller.handle({"cmd": "switch", "task": "task-a", "cwd": "/tmp/other"})


def test_status_and_listing_commands_do_not_require_idle_lock(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    store.create_session("session-a", "task-a", "/tmp/task-a")
    seed_active_execution(store, request_id="req-status", lock_state="running")
    controller = Controller(store=store, runner=FakeRunner(), config=make_config(tmp_path))

    assert controller.handle({"cmd": "status"})["lock_state"] == "running"
    assert len(controller.handle({"cmd": "list-sessions"})["sessions"]) == 1


def test_help_does_not_require_idle_lock_and_returns_usage(tmp_path):
    store = make_store(tmp_path)
    seed_active_execution(store, request_id="req-help", lock_state="running")
    controller = Controller(store=store, runner=FakeRunner(), config=make_config(tmp_path))

    result = controller.handle({"cmd": "help"})

    assert result["subject_prefix"] == "[codex]"
    assert "help" in result["commands"]
    assert result["command_envelope"]["start"] == "[codex-command]"


def test_resume_with_task_uses_latest_session_of_that_task(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    store.create_session("session-a", "task-a", "/tmp/task-a")
    controller = Controller(store=store, runner=FakeRunner(), config=make_config(tmp_path))

    resolved = controller.resolve_followup_target({"cmd": "resume", "task": "task-a"})
    assert resolved.session_id == "session-a"


def test_resume_rejects_explicit_cwd_and_mismatched_task_session(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    store.create_task("task-b", "/tmp/task-b")
    store.create_session("session-a", "task-a", "/tmp/task-a")
    controller = Controller(store=store, runner=FakeRunner(), config=make_config(tmp_path))

    with pytest.raises(ValueError):
        controller.handle({"cmd": "resume", "session": "session-a", "cwd": "/tmp/other", "prompt": "continue"})
    with pytest.raises(ValueError):
        controller.handle({"cmd": "resume", "session": "session-a", "task": "task-b", "prompt": "continue"})


def test_query_targets_existing_session_without_creating_new_session(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    store.create_session("session-a", "task-a", "/tmp/task-a")
    runner = FakeRunner()
    controller = Controller(store=store, runner=runner, config=make_config(tmp_path))

    controller.handle({"cmd": "query", "task": "task-a", "prompt": "status?"})

    assert runner.resume_calls == 1
    assert store.count_sessions() == 1
    assert store.get_task("task-a").latest_session_id == "session-a"


def test_run_is_rejected_while_busy_without_force(tmp_path):
    store = make_store(tmp_path)
    seed_active_execution(store, request_id="req-run-busy", lock_state="running")
    controller = Controller(store=store, runner=FakeRunner(), config=make_config(tmp_path))

    with pytest.raises(ControllerBusyError):
        controller.handle({"cmd": "run", "task": "task-a", "cwd": "/tmp/task-a", "prompt": "do work"})


def test_switch_updates_task_cwd_only_when_idle(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/old")
    controller = Controller(store=store, runner=FakeRunner(), config=make_config(tmp_path))

    controller.handle({"cmd": "switch", "task": "task-a", "cwd": "/tmp/new"})
    assert store.get_task("task-a").cwd == "/tmp/new"


def test_switch_creates_new_task_when_task_and_cwd_are_supplied(tmp_path):
    store = make_store(tmp_path)
    controller = Controller(store=store, runner=FakeRunner(), config=make_config(tmp_path))

    controller.handle({"cmd": "switch", "task": "task-b", "cwd": "/tmp/task-b"})
    assert store.get_task("task-b").cwd == "/tmp/task-b"


def test_archive_session_requires_explicit_session(tmp_path):
    controller = _controller(tmp_path)
    with pytest.raises(ValueError):
        controller.handle({"cmd": "archive-session"})


def test_archive_session_rejects_while_busy_and_default_lists_hide_archived(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    store.create_session("session-a", "task-a", "/tmp/task-a")
    store.create_session("session-b", "task-a", "/tmp/task-a")
    seed_active_execution(store, request_id="req-archive", lock_state="running")
    controller = Controller(store=store, runner=FakeRunner(), config=make_config(tmp_path))

    with pytest.raises(ControllerBusyError):
        controller.handle({"cmd": "archive-session", "session": "session-b"})

    store.clear_lock()
    controller.handle({"cmd": "archive-session", "session": "session-b"})
    sessions = controller.handle({"cmd": "list-sessions"})["sessions"]
    assert "session-b" not in [session["session_id"] for session in sessions]


def test_resume_unarchives_archived_session(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    store.create_session("session-a", "task-a", "/tmp/task-a", archived=True)
    controller = Controller(store=store, runner=FakeRunner(), config=make_config(tmp_path))

    controller.handle({"cmd": "resume", "session": "session-a", "prompt": "continue"})
    assert store.get_session("session-a").archived is False
    assert store.get_task("task-a").latest_session_id == "session-a"


def test_force_run_interrupts_then_starts_new_execution(tmp_path):
    store = make_store(tmp_path)
    seed_active_execution(store, request_id="req-force-run", lock_state="running")
    runner = FakeRunner()
    controller = Controller(store=store, runner=runner, config=make_config(tmp_path))

    controller.handle({"cmd": "force-run", "task": "task-a", "cwd": "/tmp/task-a", "prompt": "replace"})
    assert runner.interrupt_calls == 1
    assert runner.start_calls == 1


def test_recover_clears_lost_lock_when_process_is_gone(tmp_path):
    store = make_store(tmp_path)
    execution_id = seed_active_execution(store, request_id="req-recover-a", lock_state="lost")
    runner = FakeRunner(process_is_alive=False)
    controller = Controller(store=store, runner=runner, config=make_config(tmp_path))

    result = controller.handle({"cmd": "recover"})
    assert store.get_runtime_lock().lock_state == "idle"
    report = store.execution_reports_for(execution_id)[-1]
    assert report == result["final_report"]
    assert report["summary"] == "controller recovery report (process_missing)"
    execution = store.get_execution(execution_id)
    command = store.get_command(execution.command_id)
    assert command.status == "failed"
    assert command.result_summary["final_report"] == result["final_report"]


def test_automatic_stale_lock_reconciliation_clears_dead_running_lock(tmp_path):
    store = make_store(tmp_path)
    execution_id = seed_active_execution(store, request_id="req-stale", lock_state="running")
    runner = FakeRunner(process_is_alive=False)
    controller = Controller(store=store, runner=runner, config=make_config(tmp_path))

    controller.handle({"cmd": "run", "task": "task-a", "cwd": "/tmp/task-a", "prompt": "retry"})
    assert store.get_runtime_lock().lock_state == "running"
    assert runner.start_calls == 1
    report = store.execution_reports_for(execution_id)[-1]
    assert report["summary"] == "controller recovery report (stale_running_lock)"
    reconciled = store.get_command(store.get_execution(execution_id).command_id)
    assert reconciled.status == "failed"
    assert reconciled.result_summary == {"status": "failed", "final_report": report}


def test_recover_clears_lost_lock_when_process_can_be_killed(tmp_path):
    store = make_store(tmp_path)
    execution_id = seed_active_execution(store, request_id="req-recover-b", lock_state="lost")
    runner = FakeRunner(process_is_alive=True, kill_succeeds=True)
    controller = Controller(store=store, runner=runner, config=make_config(tmp_path))

    result = controller.handle({"cmd": "recover"})
    assert store.get_runtime_lock().lock_state == "idle"
    report = store.execution_reports_for(execution_id)[-1]
    assert report == result["final_report"]
    assert report["summary"] == "controller recovery report (process_killed)"
    execution = store.get_execution(execution_id)
    command = store.get_command(execution.command_id)
    assert command.status == "failed"
    assert command.result_summary["final_report"] == result["final_report"]


def test_failed_reconciliation_returns_recovery_required(tmp_path):
    store = make_store(tmp_path)
    seed_active_execution(store, request_id="req-recover-fail", lock_state="lost")
    runner = FakeRunner(process_is_alive=True, kill_succeeds=False)
    controller = Controller(store=store, runner=runner, config=make_config(tmp_path))

    with pytest.raises(RuntimeError, match="recovery_required"):
        controller.handle({"cmd": "run", "task": "task-a", "cwd": "/tmp/task-a", "prompt": "retry"})


def test_force_resume_clears_handoff_if_successor_never_starts(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    store.create_session("session-a", "task-a", "/tmp/task-a")
    seed_active_execution(store, request_id="req-force-resume", lock_state="running")
    runner = FakeRunner(start_succeeds=False, resume_succeeds=False)
    controller = Controller(store=store, runner=runner, config=make_config(tmp_path))

    with pytest.raises(RuntimeError):
        controller.handle({"cmd": "force-resume", "session": "session-a", "prompt": "continue"})
    assert store.get_runtime_lock().lock_state == "idle"


def test_force_resume_uses_latest_session_when_only_task_is_supplied(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    store.create_session("session-a", "task-a", "/tmp/task-a")
    runner = FakeRunner()
    controller = Controller(store=store, runner=runner, config=make_config(tmp_path))

    controller.handle({"cmd": "force-resume", "task": "task-a", "prompt": "continue"})
    assert runner.resume_calls == 1


def test_force_run_persists_interrupted_report_before_successor_ownership(tmp_path):
    store = make_store(tmp_path)
    execution_id = seed_active_execution(store, request_id="req-force-run-report", lock_state="running")
    runner = FakeRunner()
    controller = Controller(store=store, runner=runner, config=make_config(tmp_path))

    controller.handle({"cmd": "force-run", "task": "task-a", "cwd": "/tmp/task-a", "prompt": "replace"})
    assert store.execution_reports_for(execution_id)
    assert store.lock_history()[-3:] == ["interrupting", "handoff", "running"]


def test_run_binds_runner_thread_id_and_process_identity_to_execution(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    runner = FakeRunner(started_thread_id="thread-123")
    controller = Controller(store=store, runner=runner, config=make_config(tmp_path))

    result = controller.handle({"cmd": "run", "task": "task-a", "prompt": "do work"})
    session = store.get_session(result["session_id"])
    execution = store.get_execution(result["execution_id"])
    assert session.codex_thread_id == "thread-123"
    assert execution.pid == 111
    assert execution.process_group_id == 222


def test_resume_requires_bootstrap_skill_preflight(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    store.create_session("session-a", "task-a", "/tmp/task-a")
    runner = FakeRunner()
    bootstrap = FakeBootstrap(skill_missing=True)
    controller = Controller(store=store, runner=runner, bootstrap=bootstrap, config=make_config(tmp_path))

    with pytest.raises(RuntimeError):
        controller.handle({"cmd": "resume", "session": "session-a", "prompt": "continue"})
    assert runner.resume_calls == 0
    assert store.list_nonterminal_executions() == []
    assert store.latest_execution_report() is None


def test_start_failure_persists_failed_execution_report_and_clears_lock(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    runner = FakeRunner(start_raises=True)
    controller = Controller(store=store, runner=runner, config=make_config(tmp_path))

    with pytest.raises(RuntimeError):
        controller.handle({"cmd": "run", "task": "task-a", "prompt": "do work"})
    assert store.get_runtime_lock().lock_state == "idle"
    assert store.latest_execution_report()["report_source"] == "controller_fallback"


def test_unknown_lock_state_fails_closed(tmp_path):
    store = make_store(tmp_path)
    store.set_lock_state(lock_state="mystery")
    controller = Controller(store=store, runner=FakeRunner(), config=make_config(tmp_path))

    with pytest.raises(RuntimeError, match="recovery_required"):
        controller.handle({"cmd": "run", "task": "task-a", "cwd": "/tmp/task-a", "prompt": "retry"})


def test_duplicate_sender_request_id_does_not_start_second_execution(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    runner = FakeRunner()
    controller = Controller(store=store, runner=runner, config=make_config(tmp_path))
    envelope = {"source_type": "mail", "sender": "ops@example.com", "request_id": "req-500", "message_id": "msg-1"}

    controller.handle_inbound(envelope, {"cmd": "run", "task": "task-a", "prompt": "do work"})
    controller.handle_inbound(envelope, {"cmd": "run", "task": "task-a", "prompt": "do work"})
    assert runner.start_calls == 1


def test_inbound_uses_persisted_canonical_payload_for_duplicate_received_command(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    runner = FakeRunner()
    controller = Controller(store=store, runner=runner, config=make_config(tmp_path))
    envelope = {
        "source_type": "mail",
        "sender": "ops@example.com",
        "request_id": "req-canonical",
        "message_id": "msg-canonical-2",
    }
    store.record_command(
        source_type="mail",
        sender="ops@example.com",
        request_id="req-canonical",
        message_id="msg-canonical-1",
        parsed_command={"cmd": "run", "task": "task-a", "prompt": "original"},
    )

    result = controller.handle_inbound(
        envelope,
        {"cmd": "run", "task": "task-b", "cwd": "/tmp/task-b", "prompt": "duplicate"},
    )

    execution = store.get_execution(result["execution_id"])
    session = store.get_session(execution.session_id)
    assert session.task_id == store.get_task("task-a").task_id
    assert store.find_task("task-b") is None
    assert runner.start_calls == 1


def test_interrupt_lost_marks_lock_lost_and_persists_fallback_report(tmp_path):
    store = make_store(tmp_path)
    execution_id = seed_active_execution(store, request_id="req-interrupt-lost", lock_state="running")
    runner = FakeRunner(interrupt_exit_reason="lost")
    controller = Controller(store=store, runner=runner, config=make_config(tmp_path))

    with pytest.raises(RuntimeError, match="recovery_required"):
        controller.handle({"cmd": "interrupt"})
    assert store.get_runtime_lock().lock_state == "lost"
    assert store.execution_reports_for(execution_id)


def test_interrupt_success_returns_report_and_releases_lock(tmp_path):
    store = make_store(tmp_path)
    execution_id = seed_active_execution(store, request_id="req-interrupt-ok", lock_state="running")
    runner = FakeRunner(interrupt_exit_reason="interrupted")
    controller = Controller(store=store, runner=runner, config=make_config(tmp_path))

    result = controller.handle({"cmd": "interrupt"})
    assert "final_report" in result
    assert store.get_runtime_lock().lock_state == "idle"
    interrupted = store.get_command(store.get_execution(execution_id).command_id)
    assert interrupted.status == "failed"
    assert interrupted.result_summary == {"status": "failed", "final_report": result["final_report"]}


def test_duplicate_request_returns_cached_rejection_without_replaying(tmp_path):
    store = make_store(tmp_path)
    runner = FakeRunner()
    controller = Controller(store=store, runner=runner, config=make_config(tmp_path))
    envelope = {"source_type": "mail", "sender": "ops@example.com", "request_id": "req-501", "message_id": "msg-1"}

    first = controller.handle_inbound(envelope, {"cmd": "run", "task": "new-task", "prompt": "do work"})

    result = controller.handle_inbound(envelope, {"cmd": "run", "task": "new-task", "prompt": "do work"})
    assert first["status"] == "rejected"
    assert result["status"] == "rejected"
    assert runner.start_calls == 0


def test_duplicate_inflight_request_does_not_replay_execution(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    runner = FakeRunner()
    controller = Controller(store=store, runner=runner, config=make_config(tmp_path))
    envelope = {"source_type": "mail", "sender": "ops@example.com", "request_id": "req-550", "message_id": "msg-550"}
    command = store.record_command(
        source_type="mail",
        sender="ops@example.com",
        request_id="req-550",
        message_id="msg-550",
        parsed_command={"cmd": "run", "task": "task-a", "prompt": "do work"},
    )
    assert store.claim_command(command.command_id) is True

    result = controller.handle_inbound(envelope, {"cmd": "run", "task": "task-a", "prompt": "do work"})
    assert result["status"] == "running"
    assert result["command_id"] == command.command_id
    assert runner.start_calls == 0


def test_duplicate_started_inbound_command_reports_running_until_finalized(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    runner = FakeRunner()
    controller = Controller(store=store, runner=runner, config=make_config(tmp_path))
    envelope = {
        "source_type": "mail",
        "sender": "ops@example.com",
        "request_id": "req-live-dup",
        "message_id": "msg-live-dup",
    }

    first = controller.handle_inbound(envelope, {"cmd": "run", "task": "task-a", "prompt": "do work"})
    command_id = store.get_execution(first["execution_id"]).command_id

    duplicate = controller.handle_inbound(
        envelope,
        {"cmd": "run", "task": "task-a", "prompt": "later duplicate"},
    )

    assert duplicate == {"status": "running", "command_id": command_id}
    assert runner.start_calls == 1
    command = store.get_command(command_id)
    assert command.status == "running"
    assert command.finished_at is None


def test_duplicate_inbound_request_returns_terminal_report_after_interrupt(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    runner = FakeRunner(interrupt_exit_reason="interrupted")
    controller = Controller(store=store, runner=runner, config=make_config(tmp_path))
    envelope = {
        "source_type": "mail",
        "sender": "ops@example.com",
        "request_id": "req-live-interrupt",
        "message_id": "msg-live-interrupt",
    }

    first = controller.handle_inbound(envelope, {"cmd": "run", "task": "task-a", "prompt": "do work"})
    controller.handle({"cmd": "interrupt"})

    duplicate = controller.handle_inbound(
        envelope,
        {"cmd": "status", "task": "task-a", "prompt": "later duplicate"},
    )

    assert duplicate["status"] == "failed"
    assert "final_report" in duplicate
    assert duplicate["final_report"]["execution_status"] == "interrupted"


def test_inbound_interrupt_command_finishes_with_terminal_report(tmp_path):
    store = make_store(tmp_path)
    seed_active_execution(store, request_id="req-inbound-interrupt-target", lock_state="running")
    controller = Controller(
        store=store,
        runner=FakeRunner(interrupt_exit_reason="interrupted"),
        config=make_config(tmp_path),
    )
    envelope = {
        "source_type": "mail",
        "sender": "ops@example.com",
        "request_id": "req-inbound-interrupt",
        "message_id": "msg-inbound-interrupt",
    }

    result = controller.handle_inbound(envelope, {"cmd": "interrupt"})

    command = store.find_command_by_sender_request("ops@example.com", "req-inbound-interrupt")
    assert result["final_report"]["execution_status"] == "interrupted"
    assert command is not None
    assert command.status == "succeeded"
    assert command.result_summary == result


def test_duplicate_inbound_request_returns_terminal_report_after_stale_reconcile(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    runner = FakeRunner(process_is_alive=False)
    controller = Controller(store=store, runner=runner, config=make_config(tmp_path))
    envelope = {
        "source_type": "mail",
        "sender": "ops@example.com",
        "request_id": "req-live-stale",
        "message_id": "msg-live-stale",
    }

    controller.handle_inbound(envelope, {"cmd": "run", "task": "task-a", "prompt": "do work"})
    controller.handle({"cmd": "run", "task": "task-a", "cwd": "/tmp/task-a", "prompt": "retry"})

    duplicate = controller.handle_inbound(
        envelope,
        {"cmd": "status", "task": "task-a", "prompt": "later duplicate"},
    )

    assert duplicate["status"] == "failed"
    assert "final_report" in duplicate
    assert duplicate["final_report"]["summary"] == "controller recovery report (stale_running_lock)"


def test_running_lock_with_missing_execution_fails_closed(tmp_path):
    store = make_store(tmp_path)
    execution_id = seed_active_execution(store, request_id="req-missing-exec", lock_state="running")
    with store._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("DELETE FROM executions WHERE execution_id = ?", (execution_id,))
    controller = Controller(store=store, runner=FakeRunner(), config=make_config(tmp_path))

    with pytest.raises(ControllerBusyError):
        controller.handle({"cmd": "run", "task": "task-a", "cwd": "/tmp/task-a", "prompt": "retry"})
    assert store.get_runtime_lock().lock_state == "running"


def test_recover_failure_moves_system_into_lost_lock_safe_mode(tmp_path):
    store = make_store(tmp_path)
    seed_active_execution(store, request_id="req-recover-live", lock_state="running")
    runner = FakeRunner(process_is_alive=True, kill_succeeds=False)
    controller = Controller(store=store, runner=runner, config=make_config(tmp_path))

    with pytest.raises(RuntimeError, match="recovery_required"):
        controller.handle({"cmd": "recover"})
    assert store.get_runtime_lock().lock_state == "lost"

    with pytest.raises(RuntimeError, match="recovery_required"):
        controller.handle({"cmd": "force-run", "task": "task-a", "cwd": "/tmp/task-a", "prompt": "retry"})


def test_force_run_with_missing_execution_requires_recover(tmp_path):
    store = make_store(tmp_path)
    execution_id = seed_active_execution(store, request_id="req-recover-missing", lock_state="running")
    with store._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("DELETE FROM executions WHERE execution_id = ?", (execution_id,))
    controller = Controller(store=store, runner=FakeRunner(), config=make_config(tmp_path))

    with pytest.raises(RuntimeError, match="recovery_required"):
        controller.handle({"cmd": "force-run", "task": "task-a", "cwd": "/tmp/task-a", "prompt": "retry"})
    assert store.get_runtime_lock().lock_state == "running"


def test_inbound_runtime_failure_preserves_failed_report_for_replay(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    runner = FakeRunner(start_raises=True)
    controller = Controller(store=store, runner=runner, config=make_config(tmp_path))
    envelope = {"source_type": "mail", "sender": "ops@example.com", "request_id": "req-700", "message_id": "msg-700"}

    result = controller.handle_inbound(envelope, {"cmd": "run", "task": "task-a", "prompt": "do work"})

    command = store.get_command(
        store._connect().execute("SELECT command_id FROM commands WHERE request_id = ?", ("req-700",)).fetchone()[0]
    )
    assert result["status"] == "failed"
    assert "final_report" in result
    assert "runner start failed: start failed" in result["error"]
    assert command.status == "failed"
    assert command.result_summary == result


def test_inbound_start_failure_preserves_failed_report_for_replay(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    runner = FakeRunner(start_succeeds=False)
    controller = Controller(store=store, runner=runner, config=make_config(tmp_path))
    envelope = {"source_type": "mail", "sender": "ops@example.com", "request_id": "req-701", "message_id": "msg-701"}

    result = controller.handle_inbound(envelope, {"cmd": "run", "task": "task-a", "prompt": "do work"})

    command = store.get_command(
        store._connect().execute("SELECT command_id FROM commands WHERE request_id = ?", ("req-701",)).fetchone()[0]
    )
    assert result["status"] == "failed"
    assert "final_report" in result
    assert command.status == "failed"
    assert command.result_summary == result


def test_inbound_recovery_required_is_cached_without_rejected_overwrite(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    runner = FakeRunner(started_pid=0, started_process_group_id=0)
    controller = Controller(store=store, runner=runner, config=make_config(tmp_path))
    envelope = {"source_type": "mail", "sender": "ops@example.com", "request_id": "req-702", "message_id": "msg-702"}

    result = controller.handle_inbound(envelope, {"cmd": "run", "task": "task-a", "prompt": "do work"})

    command = store.get_command(
        store._connect().execute("SELECT command_id FROM commands WHERE request_id = ?", ("req-702",)).fetchone()[0]
    )
    assert result == {"status": "recovery_required", "error": "recovery_required"}
    assert command.status == "failed"
    assert command.result_summary == result


def test_finalize_execution_attaches_report_and_releases_active_lock(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    controller = Controller(store=store, runner=FakeRunner(), config=make_config(tmp_path))
    result = controller.handle({"cmd": "run", "task": "task-a", "prompt": "do work"})
    execution = store.get_execution(result["execution_id"])
    report_path = controller._output_path_for_execution(result["session_id"], result["execution_id"])
    report_path.write_text(
        '{"execution_status":"completed","report_source":"codex_final","bootstrap_skill_loaded":true,'
        '"summary":"ok","current_task":"task-a","current_session":"%s","cwd":"/tmp/task-a",'
        '"last_known_action":"done","completed_work":["done"],"modified_files":[],"pending_work":[],"needs_attention":false}'
        % result["session_id"]
    )

    report, command = controller.finalize_execution(execution, {"exit_reason": "completed"})

    assert report["report_source"] == "codex_final"
    assert command.command_id == execution.command_id
    assert store.get_runtime_lock().lock_state == "idle"
    assert store.execution_reports_for(execution.execution_id)[-1]["report_source"] == "codex_final"


def test_programmatic_run_marks_synthetic_command_running(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    controller = Controller(store=store, runner=FakeRunner(), config=make_config(tmp_path))

    result = controller.handle({"cmd": "run", "task": "task-a", "prompt": "do work"})

    command = store.get_command(store.get_execution(result["execution_id"]).command_id)
    assert command.source_type == "controller"
    assert command.status == "running"
    assert command.finished_at is None


def test_finalize_execution_is_idempotent_and_marks_command_finished_once(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    controller = Controller(store=store, runner=FakeRunner(), config=make_config(tmp_path))
    envelope = {
        "source_type": "mail",
        "sender": "ops@example.com",
        "request_id": "req-finalize-once",
        "message_id": "msg-finalize-once",
    }
    result = controller.handle_inbound(envelope, {"cmd": "run", "task": "task-a", "prompt": "do work"})
    execution = store.get_execution(result["execution_id"])
    report_path = controller._output_path_for_execution(result["session_id"], result["execution_id"])
    report_path.write_text(
        '{"execution_status":"completed","report_source":"codex_final","bootstrap_skill_loaded":true,'
        '"summary":"ok","current_task":"task-a","current_session":"%s","cwd":"/tmp/task-a",'
        '"last_known_action":"done","completed_work":["done"],"modified_files":[],"pending_work":[],"needs_attention":false}'
        % result["session_id"]
    )

    first_report, first_command = controller.finalize_execution(execution, {"exit_reason": "completed"})
    second_report, second_command = controller.finalize_execution(execution, {"exit_reason": "completed"})

    assert first_report == second_report
    assert first_command.command_id == second_command.command_id
    assert len(store.execution_reports_for(execution.execution_id)) == 1
    command = store.get_command(execution.command_id)
    assert command.status == "succeeded"


def test_standard_run_marks_execution_starting_before_runner_start(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    observed: dict[str, object] = {}

    def on_start(**kwargs):
        execution = kwargs["execution"]
        observed["execution_id"] = execution.execution_id
        observed["execution_state"] = execution.state
        observed["lock"] = store.get_runtime_lock()

    controller = Controller(
        store=store,
        runner=FakeRunner(on_start=on_start),
        config=make_config(tmp_path),
    )

    controller.handle({"cmd": "run", "task": "task-a", "prompt": "do work"})

    lock = observed["lock"]
    assert observed["execution_state"] == "starting"
    assert lock.lock_state == "running"
    assert lock.active_execution_id == observed["execution_id"]


def test_standard_resume_marks_execution_starting_before_runner_resume(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    store.create_session("session-a", "task-a", "/tmp/task-a")
    observed: dict[str, object] = {}

    def on_resume(**kwargs):
        execution = kwargs["execution"]
        observed["execution_id"] = execution.execution_id
        observed["execution_state"] = execution.state
        observed["lock"] = store.get_runtime_lock()

    controller = Controller(
        store=store,
        runner=FakeRunner(on_resume=on_resume),
        config=make_config(tmp_path),
    )

    controller.handle({"cmd": "resume", "session": "session-a", "prompt": "continue"})

    lock = observed["lock"]
    assert observed["execution_state"] == "starting"
    assert lock.lock_state == "running"
    assert lock.active_execution_id == observed["execution_id"]


def test_standard_run_claim_fails_if_another_controller_wins_after_idle_check(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    first_runner = FakeRunner()
    second_runner = FakeRunner()
    first = Controller(store=store, runner=first_runner, config=make_config(tmp_path))
    second = Controller(store=store, runner=second_runner, config=make_config(tmp_path))
    first_command = first._normalize_command({"cmd": "run", "task": "task-a", "prompt": "first"})
    second_command = second._normalize_command({"cmd": "run", "task": "task-a", "prompt": "second"})

    first._require_idle_or_recoverable(first_command)
    second._require_idle_or_recoverable(second_command)

    winner = first._start_run(first_command)

    with pytest.raises(ControllerBusyError, match="busy"):
        second._start_run(second_command)

    assert first_runner.start_calls == 1
    assert second_runner.start_calls == 0
    sessions = store.list_sessions()
    assert len(sessions) == 1
    assert sessions[0].session_id == winner["session_id"]
    losing_command = store.get_command(str(second._transient_command_id))
    assert losing_command.status == "rejected"
    assert losing_command.result_summary == {"status": "rejected", "error": "busy"}


def test_new_task_run_claim_loss_does_not_leave_phantom_task(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    first_runner = FakeRunner()
    second_runner = FakeRunner()
    first = Controller(store=store, runner=first_runner, config=make_config(tmp_path))
    second = Controller(store=store, runner=second_runner, config=make_config(tmp_path))
    first_command = first._normalize_command({"cmd": "run", "task": "task-a", "prompt": "first"})
    second_command = second._normalize_command(
        {"cmd": "run", "task": "task-b", "cwd": "/tmp/task-b", "prompt": "second"}
    )

    first._require_idle_or_recoverable(first_command)
    second._require_idle_or_recoverable(second_command)
    first._start_run(first_command)

    with pytest.raises(ControllerBusyError, match="busy"):
        second._start_run(second_command)

    assert store.find_task("task-b") is None
    assert [task.name for task in store.list_tasks()] == ["task-a"]
    assert second_runner.start_calls == 0


def test_run_adopts_cwd_for_existing_task_without_any_sessions(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/original")
    controller = Controller(store=store, runner=FakeRunner(), config=make_config(tmp_path))

    result = controller.handle({"cmd": "run", "task": "task-a", "cwd": "/tmp/winner", "prompt": "do work"})

    assert store.get_session(result["session_id"]).cwd == "/tmp/winner"
    assert store.get_task("task-a").cwd == "/tmp/winner"


def test_recover_does_not_clear_starting_execution_without_process_identity(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    observed: dict[str, object] = {}

    def on_start(**kwargs):
        execution = kwargs["execution"]
        observed["execution_id"] = execution.execution_id
        second = Controller(
            store=store,
            runner=FakeRunner(process_is_alive=False),
            config=make_config(tmp_path),
        )
        with pytest.raises(ControllerBusyError, match="busy"):
            second.handle({"cmd": "recover"})

    controller = Controller(
        store=store,
        runner=FakeRunner(on_start=on_start),
        config=make_config(tmp_path),
    )

    result = controller.handle({"cmd": "run", "task": "task-a", "prompt": "do work"})

    assert result["execution_id"] == observed["execution_id"]
    lock = store.get_runtime_lock()
    assert lock.lock_state == "running"
    assert lock.active_execution_id == observed["execution_id"]


def test_recover_clears_stale_starting_execution_after_grace_period(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    store.create_session("session-a", "task-a", "/tmp/task-a")
    command = store.record_command(
        source_type="mail",
        sender="ops@example.com",
        request_id="req-stale-starting",
        message_id="msg-stale-starting",
        parsed_command={"cmd": "run", "task": "task-a", "prompt": "do work"},
    )
    execution = store.create_execution(command.command_id, "session-a", state="starting")
    store.transfer_lock_to(execution.execution_id, lock_state="running")
    stale_started_at = (
        datetime.now(timezone.utc) - timedelta(seconds=30)
    ).isoformat(timespec="microseconds")
    with store._connect() as conn:  # type: ignore[attr-defined]
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            "UPDATE executions SET started_at = ? WHERE execution_id = ?",
            (stale_started_at, execution.execution_id),
        )

    controller = Controller(
        store=store,
        runner=FakeRunner(process_is_alive=False),
        config=make_config(tmp_path),
    )

    result = controller.handle({"cmd": "recover"})

    refreshed = store.get_execution(execution.execution_id)
    assert result["recovered"] is True
    assert result["final_report"]["summary"] == "controller recovery report (startup_missing)"
    assert refreshed.ended_at is not None
    assert store.get_runtime_lock().lock_state == "idle"
    command = store.get_command(refreshed.command_id)
    assert command.status == "failed"
    assert command.result_summary["final_report"] == result["final_report"]


def test_recover_does_not_clear_lost_starting_execution_without_safe_abort(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    store.create_session("session-a", "task-a", "/tmp/task-a")
    command = store.record_command(
        source_type="mail",
        sender="ops@example.com",
        request_id="req-lost-starting",
        message_id="msg-lost-starting",
        parsed_command={"cmd": "run", "task": "task-a", "prompt": "do work"},
    )
    store.claim_command(command.command_id)
    execution = store.create_execution(command.command_id, "session-a", state="starting")
    store.set_lock_state(active_execution_id=execution.execution_id, lock_state="lost")
    stale_started_at = (
        datetime.now(timezone.utc) - timedelta(seconds=30)
    ).isoformat(timespec="microseconds")
    with store._connect() as conn:  # type: ignore[attr-defined]
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            "UPDATE executions SET started_at = ? WHERE execution_id = ?",
            (stale_started_at, execution.execution_id),
        )

    controller = Controller(
        store=store,
        runner=FakeRunner(process_is_alive=False),
        config=make_config(tmp_path),
    )

    with pytest.raises(RuntimeError, match="recovery_required"):
        controller.handle({"cmd": "recover"})

    refreshed = store.get_execution(execution.execution_id)
    assert refreshed.ended_at is None
    assert store.get_runtime_lock().lock_state == "lost"
    assert store.get_command(command.command_id).status == "running"


def test_recover_rechecks_current_execution_before_stale_startup_clear(tmp_path, monkeypatch):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    store.create_session("session-a", "task-a", "/tmp/task-a")
    command = store.record_command(
        source_type="mail",
        sender="ops@example.com",
        request_id="req-starting-race",
        message_id="msg-starting-race",
        parsed_command={"cmd": "run", "task": "task-a", "prompt": "do work"},
    )
    store.claim_command(command.command_id)
    execution = store.create_execution(command.command_id, "session-a", state="starting")
    store.transfer_lock_to(execution.execution_id, lock_state="running")
    stale_started_at = (
        datetime.now(timezone.utc) - timedelta(seconds=30)
    ).isoformat(timespec="microseconds")
    with store._connect() as conn:  # type: ignore[attr-defined]
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            "UPDATE executions SET started_at = ? WHERE execution_id = ?",
            (stale_started_at, execution.execution_id),
        )

    controller = Controller(
        store=store,
        runner=FakeRunner(process_is_alive=True, kill_succeeds=False),
        config=make_config(tmp_path),
    )

    def flip_to_running(execution_ref):
        store.bind_process_identity(execution_ref.execution_id, 111, 222)
        return True

    monkeypatch.setattr(controller, "_starting_execution_is_stale", flip_to_running)

    with pytest.raises(RuntimeError, match="recovery_required"):
        controller.handle({"cmd": "recover"})

    refreshed = store.get_execution(execution.execution_id)
    assert refreshed.state == "running"
    assert refreshed.ended_at is None
    assert store.get_runtime_lock().lock_state == "lost"
    assert store.get_command(command.command_id).status == "running"


def test_interrupt_rejects_starting_execution_without_process_identity(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    runner = FakeRunner()
    observed: dict[str, object] = {}

    def on_start(**kwargs):
        execution = kwargs["execution"]
        observed["execution_id"] = execution.execution_id
        second = Controller(
            store=store,
            runner=runner,
            config=make_config(tmp_path),
        )
        with pytest.raises(ControllerBusyError, match="busy"):
            second.handle({"cmd": "interrupt"})

    controller = Controller(
        store=store,
        runner=FakeRunner(on_start=on_start),
        config=make_config(tmp_path),
    )

    result = controller.handle({"cmd": "run", "task": "task-a", "prompt": "do work"})

    assert result["execution_id"] == observed["execution_id"]
    assert runner.interrupt_calls == 0


def test_run_rejects_nonpositive_process_identity_into_recovery_mode(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    runner = FakeRunner(started_pid=0, started_process_group_id=0)
    controller = Controller(store=store, runner=runner, config=make_config(tmp_path))

    with pytest.raises(RuntimeError, match="recovery_required"):
        controller.handle({"cmd": "run", "task": "task-a", "prompt": "do work"})

    with store._connect() as conn:  # type: ignore[attr-defined]
        command_id = str(conn.execute("SELECT command_id FROM commands LIMIT 1").fetchone()["command_id"])
        execution_row = conn.execute(
            "SELECT ended_at, state FROM executions LIMIT 1"
        ).fetchone()

    command = store.get_command(command_id)
    assert execution_row["ended_at"] is None
    assert execution_row["state"] == "starting"
    assert command.status == "running"
    assert store.get_runtime_lock().lock_state == "lost"
    assert runner.interrupt_calls == 0


def test_run_keeps_live_execution_when_mark_session_current_write_fails(tmp_path, monkeypatch):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    controller = Controller(store=store, runner=FakeRunner(), config=make_config(tmp_path))

    def fail_mark_session_current(session_id):
        raise sqlite3.OperationalError(f"sqlite busy for {session_id}")

    monkeypatch.setattr(store, "mark_session_current", fail_mark_session_current)

    result = controller.handle({"cmd": "run", "task": "task-a", "prompt": "do work"})

    execution = store.get_execution(result["execution_id"])
    assert execution.state == "running"
    assert execution.pid == 111
    assert execution.process_group_id == 222
    assert store.get_command(execution.command_id).status == "running"


def test_reconcile_stale_lock_does_not_clear_newer_owner(tmp_path):
    store = make_store(tmp_path)
    seed_active_execution(store, request_id="req-stale-owner", lock_state="running")
    replacement: dict[str, str] = {}

    def on_process_is_alive(**kwargs):
        del kwargs
        if replacement:
            return False
        store.create_task("task-b", "/tmp/task-b")
        store.create_session("session-b", "task-b", "/tmp/task-b")
        command = store.record_command(
            source_type="mail",
            sender="ops@example.com",
            request_id="req-new-owner",
            message_id="msg-new-owner",
            parsed_command={"cmd": "run", "task": "task-b", "prompt": "replacement"},
        )
        store.claim_command(command.command_id)
        newer = store.create_execution(command.command_id, "session-b")
        store.transfer_lock_to(newer.execution_id, lock_state="running")
        replacement["execution_id"] = newer.execution_id
        return False

    controller = Controller(
        store=store,
        runner=FakeRunner(on_process_is_alive=on_process_is_alive),
        config=make_config(tmp_path),
    )

    with pytest.raises(ControllerBusyError):
        controller.handle({"cmd": "run", "task": "task-c", "cwd": "/tmp/task-c", "prompt": "retry"})

    lock = store.get_runtime_lock()
    assert lock.lock_state == "running"
    assert lock.active_execution_id == replacement["execution_id"]


def test_force_run_prevalidates_successor_before_interrupting_current_execution(tmp_path):
    store = make_store(tmp_path)
    execution_id = seed_active_execution(store, request_id="req-force-run-prevalidate", lock_state="running")
    runner = FakeRunner()
    controller = Controller(store=store, runner=runner, config=make_config(tmp_path))

    with pytest.raises(ValueError, match="new task requires both task and cwd"):
        controller.handle({"cmd": "force-run", "task": "new-task", "prompt": "replace"})

    lock = store.get_runtime_lock()
    assert runner.interrupt_calls == 0
    assert lock.lock_state == "running"
    assert lock.active_execution_id == execution_id


def test_force_resume_prevalidates_successor_before_interrupting_current_execution(tmp_path):
    store = make_store(tmp_path)
    execution_id = seed_active_execution(store, request_id="req-force-resume-prevalidate", lock_state="running")
    runner = FakeRunner()
    controller = Controller(store=store, runner=runner, config=make_config(tmp_path))

    with pytest.raises(ValueError, match="session/task mismatch"):
        controller.handle(
            {"cmd": "force-resume", "session": "session-a", "task": "task-b", "prompt": "continue"}
        )

    lock = store.get_runtime_lock()
    assert runner.interrupt_calls == 0
    assert lock.lock_state == "running"
    assert lock.active_execution_id == execution_id


def test_force_run_handoff_claim_failure_does_not_start_orphan_successor(tmp_path, monkeypatch):
    store = make_store(tmp_path)
    original_execution_id = seed_active_execution(store, request_id="req-force-run-handoff", lock_state="running")
    runner = FakeRunner(interrupt_exit_reason="interrupted")
    controller = Controller(store=store, runner=runner, config=make_config(tmp_path))
    original_transfer_lock_to = store.transfer_lock_to
    replacement: dict[str, str] = {}

    def hijack_transfer_lock_to(
        execution_id: str,
        *,
        lock_state: str,
        expected_lock_state: str | None = None,
        expected_previous_execution_id: str | None | object = None,
    ) -> bool:
        if expected_lock_state == "handoff" and not replacement:
            store.create_task("task-b", "/tmp/task-b")
            store.create_session("session-b", "task-b", "/tmp/task-b")
            command = store.record_command(
                source_type="mail",
                sender="ops@example.com",
                request_id="req-force-run-other",
                message_id="msg-force-run-other",
                parsed_command={"cmd": "run", "task": "task-b", "prompt": "replacement"},
            )
            store.claim_command(command.command_id)
            newer = store.create_execution(command.command_id, "session-b")
            original_transfer_lock_to(newer.execution_id, lock_state="running")
            replacement["execution_id"] = newer.execution_id
            return False
        return original_transfer_lock_to(
            execution_id,
            lock_state=lock_state,
            expected_lock_state=expected_lock_state,
            expected_previous_execution_id=expected_previous_execution_id,
        )

    monkeypatch.setattr(store, "transfer_lock_to", hijack_transfer_lock_to)

    with pytest.raises(RuntimeError, match="recovery_required"):
        controller.handle({"cmd": "force-run", "task": "task-a", "cwd": "/tmp/task-a", "prompt": "replace"})

    lock = store.get_runtime_lock()
    assert runner.interrupt_calls == 1
    assert runner.start_calls == 0
    assert lock.lock_state == "running"
    assert lock.active_execution_id == replacement["execution_id"]
    assert lock.active_execution_id != original_execution_id


def test_inbound_force_run_defers_preempted_report_to_force_run_request(tmp_path):
    store = make_store(tmp_path)
    seed_active_execution(store, request_id="req-force-run-current", lock_state="running")
    controller = Controller(
        store=store,
        runner=FakeRunner(interrupt_exit_reason="interrupted"),
        config=make_config(tmp_path),
    )
    envelope = {
        "source_type": "mail",
        "sender": "ops@example.com",
        "request_id": "req-force-run-mail",
        "message_id": "msg-force-run-mail",
    }

    result = controller.handle_inbound(
        envelope,
        {"cmd": "force-run", "task": "task-a", "cwd": "/tmp/task-a", "prompt": "replace"},
    )

    predecessor = store.get_execution(
        store._connect()
        .execute(
            "SELECT execution_id FROM executions WHERE exit_reason = 'interrupted' ORDER BY rowid ASC LIMIT 1"
        )
        .fetchone()[0]
    )
    assert result["status"] == "started"
    assert predecessor.report_delivery_status is None
    assert predecessor.report_delivery_to == "ops@example.com"
    assert predecessor.report_delivery_request_id == "req-force-run-mail"
    assert predecessor.report_delivery_subject == "[codex] report force-run"


def test_explicit_followup_task_without_session_does_not_fall_back_to_current_task(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    store.create_task("task-b", "/tmp/task-b")
    store.create_session("session-a", "task-a", "/tmp/task-a")
    store.set_current_task("task-a")
    runner = FakeRunner()
    controller = Controller(store=store, runner=runner, config=make_config(tmp_path))

    with pytest.raises(ControllerError):
        controller.handle({"cmd": "resume", "task": "task-b", "prompt": "continue"})

    assert runner.resume_calls == 0


def test_new_execution_does_not_reuse_prior_last_message_report(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    controller = Controller(store=store, runner=FakeRunner(), config=make_config(tmp_path))

    first = controller.handle({"cmd": "run", "task": "task-a", "prompt": "do work"})
    first_execution = store.get_execution(first["execution_id"])
    first_report_path = controller._output_path_for_execution(first["session_id"], first["execution_id"])
    first_report_path.write_text(
        '{"execution_status":"completed","report_source":"codex_final","bootstrap_skill_loaded":true,'
        '"summary":"ok","current_task":"task-a","current_session":"%s","cwd":"/tmp/task-a",'
        '"last_known_action":"done","completed_work":["done"],"modified_files":[],"pending_work":[],"needs_attention":false}'
        % first["session_id"]
    )
    controller.finalize_execution(first_execution, {"exit_reason": "completed"})

    second = controller.handle({"cmd": "resume", "session": first["session_id"], "prompt": "continue"})
    second_execution = store.get_execution(second["execution_id"])

    report, _ = controller.finalize_execution(second_execution, {"exit_reason": "interrupted"})

    assert Path(second_execution.last_message_path).name != Path(first_execution.last_message_path).name
    assert report["report_source"] == "controller_fallback"
