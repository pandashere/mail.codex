from __future__ import annotations

from pathlib import Path

from mail_controller.cli import main
from mail_controller.service import MailControllerService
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


def test_service_help_command_returns_usage_summary(service_harness):
    reply = service_harness.process_mail(
        """
        [codex-command]
        request-id: req-help
        cmd: help
        token: s3cr3t
        [/codex-command]
        """,
        sender="ops@example.com",
        subject="[codex] help",
    )

    assert "[codex] accepted" in reply
    assert '"subject_prefix": "[codex]"' in reply
    assert '"help"' in reply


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


def test_service_uses_canonical_command_name_for_cached_terminal_report(service_harness):
    store = service_harness.store
    store.create_task("task-a", "/tmp/task-a")
    command = store.record_command(
        source_type="mail",
        sender="ops@example.com",
        request_id="req-304",
        message_id="msg-304-a",
        parsed_command={"cmd": "run", "task": "task-a", "prompt": "do work"},
    )
    store.mark_command_finished(
        command.command_id,
        status="failed",
        result_summary={
            "status": "failed",
            "final_report": {
                "execution_status": "failed",
                "report_source": "controller_fallback",
                "bootstrap_skill_loaded": True,
                "summary": "cached failure",
                "current_task": "task-a",
                "current_session": "session-a",
                "cwd": "/tmp/task-a",
                "last_known_action": "cached",
                "completed_work": [],
                "modified_files": [],
                "pending_work": [],
                "needs_attention": True,
            },
        },
    )

    reply = service_harness.process_mail(
        """
        [codex-command]
        request-id: req-304
        cmd: status
        token: s3cr3t
        [/codex-command]
        """,
        sender="ops@example.com",
        subject="[codex] status",
    )

    assert "[codex] report run" in reply
    assert "cached failure" in reply


def test_service_force_run_sends_distinct_preempted_and_successor_report_subjects(service_harness):
    service_harness.service.runner.process_is_alive = lambda execution: True
    service_harness.process_mail(
        """
        [codex-command]
        request-id: req-force-base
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
    service_harness.process_mail(
        """
        [codex-command]
        request-id: req-force-run
        cmd: force-run
        task: replacement
        cwd: /tmp/replacement
        token: s3cr3t
        prompt:
        replace the task
        [/codex-command]
        """,
        sender="ops@example.com",
        subject="[codex] force-run",
    )

    service_harness.drain_running_executions()

    subjects = [message["Subject"] for message in service_harness.smtp.sent_messages]
    assert "[codex] report force-run" in subjects
    assert "[codex] report run" in subjects


def test_service_force_resume_sends_distinct_preempted_and_successor_report_subjects(service_harness):
    store = service_harness.store
    service_harness.service.runner.process_is_alive = lambda execution: True
    store.create_task("resume-task", "/tmp/resume-task")
    store.create_session("resume-session", "resume-task", "/tmp/resume-task")

    service_harness.process_mail(
        """
        [codex-command]
        request-id: req-force-resume-base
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
    service_harness.process_mail(
        f"""
        [codex-command]
        request-id: req-force-resume
        cmd: force-resume
        session: resume-session
        token: s3cr3t
        prompt:
        continue the task
        [/codex-command]
        """,
        sender="ops@example.com",
        subject="[codex] force-resume",
    )

    service_harness.drain_running_executions()

    subjects = [message["Subject"] for message in service_harness.smtp.sent_messages]
    assert "[codex] report force-resume" in subjects
    assert "[codex] report resume" in subjects


def test_overlapping_drainers_do_not_send_duplicate_reports(service_harness):
    service_harness.process_mail(
        """
        [codex-command]
        request-id: req-305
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
    execution = service_harness.store.list_nonterminal_executions()[0]

    second_service = MailControllerService(
        config=service_harness.service.config,
        email_adapter=service_harness.email_adapter,
        controller=service_harness.controller,
        store=service_harness.store,
        runner=service_harness.service.runner,
    )
    service_harness.service.store.list_nonterminal_executions = lambda: [execution]
    second_service.store.list_nonterminal_executions = lambda: [execution]
    service_harness.service.runner.poll = lambda execution: {"exit_reason": "completed", "state": "ended"}
    second_service.runner.poll = lambda execution: {"exit_reason": "completed", "state": "ended"}

    service_harness.service.drain_running_executions()
    second_service.drain_running_executions()

    report_subjects = [
        message["Subject"]
        for message in service_harness.smtp.sent_messages
        if message["Subject"] == "[codex] report run"
    ]
    assert len(report_subjects) == 1


def test_drain_retries_terminal_report_delivery_for_already_ended_execution(service_harness):
    service_harness.process_mail(
        """
        [codex-command]
        request-id: req-306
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
    execution = service_harness.store.list_nonterminal_executions()[0]
    report, _ = service_harness.controller.finalize_execution(
        execution,
        {"exit_reason": "completed", "state": "ended"},
    )
    assert report["report_source"] == "controller_fallback"
    sent_before = len(service_harness.smtp.sent_messages)

    service_harness.service.drain_running_executions()

    sent_after = len(service_harness.smtp.sent_messages)
    assert sent_after == sent_before + 1
    assert service_harness.smtp.sent_messages[-1]["Subject"] == "[codex] report run"


def test_inline_interrupt_report_is_not_replayed_by_followup_drain(service_harness):
    store = service_harness.store
    store.create_task("task-a", "/tmp/task-a")
    store.create_session("session-a", "task-a", "/tmp/task-a")
    command = store.record_command(
        source_type="mail",
        sender="ops@example.com",
        request_id="req-inline-run",
        message_id="msg-inline-run",
        parsed_command={"cmd": "run", "task": "task-a", "prompt": "do work"},
    )
    execution = store.create_execution(command.command_id, "session-a")
    store.bind_process_identity(execution.execution_id, 111, 222)
    store.transfer_lock_to(execution.execution_id, lock_state="running")
    service_harness.service.runner.process_is_alive = lambda execution: True
    sent_before = len(service_harness.smtp.sent_messages)

    interrupt_reply = service_harness.process_mail(
        """
        [codex-command]
        request-id: req-inline-interrupt
        cmd: interrupt
        token: s3cr3t
        [/codex-command]
        """,
        sender="ops@example.com",
        subject="[codex] interrupt",
    )
    assert "[codex] report interrupt" in interrupt_reply

    service_harness.service.drain_running_executions()

    report_subjects = [
        message["Subject"]
        for message in service_harness.smtp.sent_messages[sent_before:]
        if message["Subject"] == "[codex] report run"
    ]
    assert report_subjects == []


def test_inline_recover_report_is_not_replayed_by_followup_drain(service_harness):
    store = service_harness.store
    store.create_task("task-a", "/tmp/task-a")
    store.create_session("session-a", "task-a", "/tmp/task-a")
    command = store.record_command(
        source_type="mail",
        sender="ops@example.com",
        request_id="req-inline-recover-run",
        message_id="msg-inline-recover-run",
        parsed_command={"cmd": "run", "task": "task-a", "prompt": "do work"},
    )
    execution = store.create_execution(command.command_id, "session-a")
    store.bind_process_identity(execution.execution_id, 111, 222)
    store.transfer_lock_to(execution.execution_id, lock_state="lost")
    sent_before = len(service_harness.smtp.sent_messages)

    recover_reply = service_harness.process_mail(
        """
        [codex-command]
        request-id: req-inline-recover
        cmd: recover
        token: s3cr3t
        [/codex-command]
        """,
        sender="ops@example.com",
        subject="[codex] recover",
    )
    assert "[codex] report recover" in recover_reply

    service_harness.service.drain_running_executions()

    report_subjects = [
        message["Subject"]
        for message in service_harness.smtp.sent_messages[sent_before:]
        if message["Subject"] == "[codex] report run"
    ]
    assert report_subjects == []


def test_inline_interrupt_send_failure_resets_delivery_state(service_harness, monkeypatch):
    store = service_harness.store
    store.create_task("task-a", "/tmp/task-a")
    store.create_session("session-a", "task-a", "/tmp/task-a")
    command = store.record_command(
        source_type="mail",
        sender="ops@example.com",
        request_id="req-inline-fail-run",
        message_id="msg-inline-fail-run",
        parsed_command={"cmd": "run", "task": "task-a", "prompt": "do work"},
    )
    execution = store.create_execution(command.command_id, "session-a")
    store.bind_process_identity(execution.execution_id, 111, 222)
    store.transfer_lock_to(execution.execution_id, lock_state="running")
    service_harness.service.runner.process_is_alive = lambda execution: True

    def raise_once(*args, **kwargs):
        raise RuntimeError("smtp failed")

    monkeypatch.setattr(service_harness.email_adapter, "send_reply", raise_once)

    with pytest.raises(RuntimeError, match="smtp failed"):
        service_harness.process_mail(
            """
            [codex-command]
            request-id: req-inline-fail
            cmd: interrupt
            token: s3cr3t
            [/codex-command]
            """,
            sender="ops@example.com",
            subject="[codex] interrupt",
        )

    refreshed = store.get_execution(execution.execution_id)
    assert refreshed.report_delivery_status is None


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
