from __future__ import annotations

from pathlib import Path

import pytest

from mail_controller.controller import Controller, ControllerBusyError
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
    seed_active_execution(store, request_id="req-interrupt-ok", lock_state="running")
    runner = FakeRunner(interrupt_exit_reason="interrupted")
    controller = Controller(store=store, runner=runner, config=make_config(tmp_path))

    result = controller.handle({"cmd": "interrupt"})
    assert "final_report" in result
    assert store.get_runtime_lock().lock_state == "idle"


def test_duplicate_request_returns_cached_rejection_without_replaying(tmp_path):
    store = make_store(tmp_path)
    runner = FakeRunner()
    controller = Controller(store=store, runner=runner, config=make_config(tmp_path))
    envelope = {"source_type": "mail", "sender": "ops@example.com", "request_id": "req-501", "message_id": "msg-1"}

    with pytest.raises(ValueError):
        controller.handle_inbound(envelope, {"cmd": "run", "task": "new-task", "prompt": "do work"})

    result = controller.handle_inbound(envelope, {"cmd": "run", "task": "new-task", "prompt": "do work"})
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


def test_running_lock_with_missing_execution_fails_closed(tmp_path):
    store = make_store(tmp_path)
    execution_id = seed_active_execution(store, request_id="req-missing-exec", lock_state="running")
    with store._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("DELETE FROM executions WHERE execution_id = ?", (execution_id,))
    controller = Controller(store=store, runner=FakeRunner(), config=make_config(tmp_path))

    with pytest.raises(RuntimeError, match="recovery_required"):
        controller.handle({"cmd": "run", "task": "task-a", "cwd": "/tmp/task-a", "prompt": "retry"})
    assert store.get_runtime_lock().lock_state == "lost"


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


def test_recover_with_missing_execution_requires_safe_mode_before_clearing(tmp_path):
    store = make_store(tmp_path)
    execution_id = seed_active_execution(store, request_id="req-recover-missing", lock_state="running")
    with store._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("DELETE FROM executions WHERE execution_id = ?", (execution_id,))
    controller = Controller(store=store, runner=FakeRunner(), config=make_config(tmp_path))

    with pytest.raises(RuntimeError, match="recovery_required"):
        controller.handle({"cmd": "recover"})
    assert store.get_runtime_lock().lock_state == "lost"

    result = controller.handle({"cmd": "recover"})
    assert result == {"lock_state": "idle", "recovered": True}
    assert store.get_runtime_lock().lock_state == "idle"


@pytest.mark.parametrize("lock_state", ["interrupting", "handoff"])
def test_stale_transitional_locks_enter_safe_mode(lock_state, tmp_path):
    store = make_store(tmp_path)
    seed_active_execution(store, request_id=f"req-{lock_state}", lock_state=lock_state)
    controller = Controller(
        store=store,
        runner=FakeRunner(process_is_alive=False),
        config=make_config(tmp_path),
    )

    with pytest.raises(RuntimeError, match="recovery_required"):
        controller.handle({"cmd": "run", "task": "task-a", "cwd": "/tmp/task-a", "prompt": "retry"})
    assert store.get_runtime_lock().lock_state == "lost"


def test_inbound_runtime_failure_is_recorded_as_rejected_for_replay(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    runner = FakeRunner(start_raises=True)
    controller = Controller(store=store, runner=runner, config=make_config(tmp_path))
    envelope = {"source_type": "mail", "sender": "ops@example.com", "request_id": "req-700", "message_id": "msg-700"}

    with pytest.raises(RuntimeError):
        controller.handle_inbound(envelope, {"cmd": "run", "task": "task-a", "prompt": "do work"})

    command = store.get_command(
        store._connect().execute("SELECT command_id FROM commands WHERE request_id = ?", ("req-700",)).fetchone()[0]
    )
    assert command.status == "rejected"
    assert command.result_summary == {"status": "rejected", "error": "start failed"}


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
        '"last_known_action":"done","artifacts_or_changes":[],"next_recommended_action":[],"needs_attention":false}'
        % result["session_id"]
    )

    report, command = controller.finalize_execution(execution, {"exit_reason": "completed"})

    assert report["report_source"] == "codex_final"
    assert command.command_id == execution.command_id
    assert store.get_runtime_lock().lock_state == "idle"
    assert store.execution_reports_for(execution.execution_id)[-1]["report_source"] == "codex_final"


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
        '"last_known_action":"done","artifacts_or_changes":[],"next_recommended_action":[],"needs_attention":false}'
        % first["session_id"]
    )
    controller.finalize_execution(first_execution, {"exit_reason": "completed"})

    second = controller.handle({"cmd": "resume", "session": first["session_id"], "prompt": "continue"})
    second_execution = store.get_execution(second["execution_id"])

    report, _ = controller.finalize_execution(second_execution, {"exit_reason": "interrupted"})

    assert Path(second_execution.last_message_path).name != Path(first_execution.last_message_path).name
    assert report["report_source"] == "controller_fallback"
