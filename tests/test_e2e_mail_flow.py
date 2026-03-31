from __future__ import annotations


def test_e2e_run_command_creates_session_and_reply(service_harness):
    replies = service_harness.process_mail_and_drain(
        """
        [codex-command]
        request-id: req-200
        cmd: run
        task: mail-controller
        cwd: /tmp/mail-controller
        token: s3cr3t
        prompt:
        start the task
        [/codex-command]
        """
    )
    assert "accepted" in replies[0].lower()
    assert "report_source" in replies[-1]
    assert service_harness.store.list_sessions()


def test_e2e_quoted_old_command_does_not_trigger(service_harness):
    reply = service_harness.process_mail("> [codex-command]\n> request-id: req-old\n> cmd: run\n")
    assert "rejected" in reply.lower()


def test_e2e_query_reuses_existing_session(service_harness):
    service_harness.process_mail_and_drain(
        """
        [codex-command]
        request-id: req-201
        cmd: run
        task: mail-controller
        cwd: /tmp/mail-controller
        token: s3cr3t
        prompt:
        start the task
        [/codex-command]
        """
    )
    before = service_harness.store.count_sessions()
    service_harness.process_mail_and_drain(
        """
        [codex-command]
        request-id: req-202
        cmd: query
        task: mail-controller
        token: s3cr3t
        prompt:
        what is the current state?
        [/codex-command]
        """
    )
    assert service_harness.store.count_sessions() == before
