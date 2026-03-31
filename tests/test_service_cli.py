from __future__ import annotations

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
