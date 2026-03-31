from __future__ import annotations

from mail_controller.email_adapter import EmailAdapter


def test_poll_once_returns_only_valid_command_messages(fake_imap, fake_smtp, config):
    adapter = EmailAdapter(config=config, imap_client=fake_imap, smtp_client=fake_smtp)
    messages = adapter.poll_once()
    assert [msg.request_id for msg in messages] == ["req-100"]


def test_poll_once_rejects_invalid_subject_and_sends_structured_reply(fake_imap, fake_smtp, config):
    adapter = EmailAdapter(config=config, imap_client=fake_imap, smtp_client=fake_smtp)
    adapter.poll_once()
    assert any("rejected" in message.get_content().lower() for message in fake_smtp.sent_messages)


def test_send_reply_preserves_request_id(fake_imap, fake_smtp, config):
    adapter = EmailAdapter(config=config, imap_client=fake_imap, smtp_client=fake_smtp)
    adapter.send_reply(
        to_address="ops@example.com",
        subject="[codex] status",
        body="ok",
        request_id="req-100",
    )
    assert "req-100" in fake_smtp.sent_messages[0].get_content()
