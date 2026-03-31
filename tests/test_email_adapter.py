from __future__ import annotations

from email.message import EmailMessage

from mail_controller.email_adapter import EmailAdapter
from tests.conftest import FakeImapClient


def test_poll_once_returns_only_valid_command_messages(fake_imap, fake_smtp, config):
    adapter = EmailAdapter(config=config, imap_client=fake_imap, smtp_client=fake_smtp)
    messages = adapter.poll_once()
    assert [msg.request_id for msg in messages] == ["req-100"]
    assert messages[0].envelope["message_id"] == "<msg-1@example.com>"


def test_poll_once_rejects_malformed_trusted_command_mail(fake_imap, fake_smtp, config):
    adapter = EmailAdapter(config=config, imap_client=fake_imap, smtp_client=fake_smtp)
    adapter.poll_once()
    assert any("rejected" in message.get_content().lower() for message in fake_smtp.sent_messages)


def test_poll_once_ignores_non_command_mail_without_backscatter(fake_smtp, config):
    body = """
    hello team, here is a status update with no command envelope
    """
    messages = {
        b"1": _rfc822(body=body, sender="ops@example.com", subject="status", message_id="<msg-a@example.com>"),
        b"2": _rfc822(body=body, sender="stranger@example.com", subject="[codex] run", message_id="<msg-b@example.com>"),
    }
    adapter = EmailAdapter(config=config, imap_client=FakeImapClient(messages), smtp_client=fake_smtp)
    assert adapter.poll_once() == []
    assert fake_smtp.sent_messages == []


def test_poll_once_transport_fetch_failure_is_not_rejected(fake_smtp, config):
    class BrokenFetchImap:
        def select(self, folder: str):
            return "OK", [b""]

        def search(self, charset, criteria):
            return "OK", [b"1"]

        def fetch(self, uid, query):
            return "NO", []

    adapter = EmailAdapter(config=config, imap_client=BrokenFetchImap(), smtp_client=fake_smtp)
    assert adapter.poll_once() == []
    assert fake_smtp.sent_messages == []


def test_send_reply_preserves_request_id(fake_imap, fake_smtp, config):
    adapter = EmailAdapter(config=config, imap_client=fake_imap, smtp_client=fake_smtp)
    adapter.send_reply(
        to_address="ops@example.com",
        subject="[codex] status",
        body="ok",
        request_id="req-100",
    )
    assert "req-100" in fake_smtp.sent_messages[0].get_content()


def _rfc822(*, body: str, sender: str, subject: str, message_id: str) -> bytes:
    message = EmailMessage()
    message["From"] = sender
    message["To"] = "controller@example.com"
    message["Subject"] = subject
    message["Message-ID"] = message_id
    message.set_content(body)
    return message.as_bytes()
