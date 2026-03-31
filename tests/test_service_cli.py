from __future__ import annotations

from pathlib import Path

from mail_controller.cli import main
import pytest

from mail_controller.controller import ControllerBusyError


def test_poll_once_runs_without_looping(monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr("mail_controller.cli.poll_once_command", lambda: calls.append("poll-once") or 0)
    assert main(["poll-once"]) == 0
    assert calls == ["poll-once"]


def test_serve_runs_with_explicit_interval(monkeypatch):
    calls: list[int] = []
    monkeypatch.setattr(
        "mail_controller.cli.serve_command",
        lambda interval_seconds: calls.append(interval_seconds) or 0,
    )
    assert main(["serve", "--interval-seconds", "7"]) == 0
    assert calls == [7]


def test_recover_command_invokes_controller_recovery(monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr("mail_controller.cli.run_recover", lambda: calls.append("recover") or 0)
    assert main(["recover"]) == 0
    assert calls == ["recover"]


def test_service_sends_terminal_report_reply(service_harness):
    service_harness.process_mail(
        """
        [codex-command]
        request-id: req-300
        cmd: run
        task: mail-controller
        cwd: /tmp/mail-controller
        token: s3cr3t
        prompt:
        start the task
        [/codex-command]
        """,
        sender="ops@example.com",
        subject="[codex] run",
    )
    service_harness.drain_running_executions()
    assert any("report_source" in message.get_content() for message in service_harness.smtp.sent_messages)


def test_service_marks_processed_command_mail_seen(service_harness):
    service_harness.email_adapter.enqueue(
        body="""
        [codex-command]
        request-id: req-302
        cmd: status
        token: s3cr3t
        [/codex-command]
        """,
        sender="ops@example.com",
        subject="[codex] status",
    )

    service_harness.service.poll_once()
    first_count = len(service_harness.smtp.sent_messages)
    service_harness.service.poll_once()

    assert service_harness.email_adapter.marked_uids == ["uid-req-302"]
    assert len(service_harness.smtp.sent_messages) == first_count


def test_service_drain_skips_starting_execution_without_process_identity(service_harness):
    store = service_harness.store
    store.create_task("task-a", "/tmp/task-a")
    store.create_session("session-a", "task-a", "/tmp/task-a")
    command = store.record_command(
        source_type="mail",
        sender="ops@example.com",
        request_id="req-starting-drain",
        message_id="msg-starting-drain",
        parsed_command={"cmd": "run", "task": "task-a", "prompt": "do work"},
    )
    execution = store.create_execution(command.command_id, "session-a", state="starting")
    with store._connect() as conn:  # type: ignore[attr-defined]
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            "UPDATE executions SET last_message_path = ? WHERE execution_id = ?",
            (str(Path("/tmp/starting-report.json")), execution.execution_id),
        )

    service_harness.drain_running_executions()

    refreshed = store.get_execution(execution.execution_id)
    assert refreshed.ended_at is None
    assert refreshed.state == "starting"
    assert service_harness.smtp.sent_messages == []


def test_service_sends_reject_reply_for_cached_recovery_required_result(service_harness, monkeypatch):
    def return_recovery_required(envelope, parsed_command):
        del envelope, parsed_command
        return {"status": "recovery_required", "error": "recovery_required"}

    monkeypatch.setattr(service_harness.controller, "handle_inbound", return_recovery_required)
    reply = service_harness.process_mail(
        """
        [codex-command]
        request-id: req-303
        cmd: run
        task: mail-controller
        cwd: /tmp/mail-controller
        token: s3cr3t
        prompt:
        start the task
        [/codex-command]
        """,
        sender="ops@example.com",
        subject="[codex] run",
    )

    assert "[codex] rejected" in reply
    assert "recovery_required" in reply


@pytest.mark.parametrize("error", [ControllerBusyError("busy"), RuntimeError("recovery_required")])
def test_service_sends_reject_reply_on_busy_or_recovery_required(service_harness, error):
    service_harness.controller.force_error = error
    service_harness.process_mail(
        """
        [codex-command]
        request-id: req-301
        cmd: run
        task: mail-controller
        cwd: /tmp/mail-controller
        token: s3cr3t
        prompt:
        start the task
        [/codex-command]
        """,
        sender="ops@example.com",
        subject="[codex] run",
    )
    assert any("rejected" in message.get_content().lower() for message in service_harness.smtp.sent_messages)
