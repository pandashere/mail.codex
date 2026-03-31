from __future__ import annotations

from email.message import EmailMessage
from pathlib import Path

import pytest

from mail_controller.config import Config


def build_test_config(tmp_path: Path) -> Config:
    runtime_dir = tmp_path / "runtime"
    return Config(
        shared_secret="s3cr3t",
        state_db_path=runtime_dir / "state.db",
        runtime_dir=runtime_dir,
        codex_bin="codex",
        codex_skill_dir=tmp_path / "skills",
        imap_host="imap.example.com",
        imap_port=993,
        imap_user="imap-user",
        imap_password="imap-pass",
        imap_folder="INBOX",
        smtp_host="smtp.example.com",
        smtp_port=465,
        smtp_user="smtp-user",
        smtp_password="smtp-pass",
        smtp_from="controller@example.com",
        allowed_senders=frozenset({"ops@example.com"}),
        subject_prefix="[codex]",
        poll_interval_seconds=30,
        interrupt_grace_seconds=0.1,
        interrupt_hard_stop_seconds=0.1,
    )


class FakeImapClient:
    def __init__(self, messages: dict[bytes, bytes]) -> None:
        self._messages = messages
        self._selected_folder: str | None = None

    @classmethod
    def from_messages(
        cls,
        *,
        valid_messages: list[str],
        invalid_messages: list[str],
    ) -> "FakeImapClient":
        payloads: dict[bytes, bytes] = {}
        uid = 1
        for fixture_path in valid_messages:
            payloads[str(uid).encode()] = _build_rfc822(
                body=Path(fixture_path).read_text(),
                sender="ops@example.com",
                subject="[codex] status",
            )
            uid += 1
        for fixture_path in invalid_messages:
            payloads[str(uid).encode()] = _build_rfc822(
                body=Path(fixture_path).read_text(),
                sender="ops@example.com",
                subject="status",
            )
            uid += 1
        return cls(payloads)

    def select(self, folder: str) -> tuple[str, list[bytes]]:
        self._selected_folder = folder
        return "OK", [b""]

    def search(self, charset: str | None, criteria: str) -> tuple[str, list[bytes]]:
        del charset, criteria
        if self._selected_folder is None:
            raise AssertionError("select() must be called before search()")
        uids = b" ".join(self._messages.keys())
        return "OK", [uids]

    def fetch(self, uid: bytes, query: str) -> tuple[str, list[tuple[bytes, bytes]]]:
        del query
        if uid not in self._messages:
            return "NO", []
        return "OK", [(b"RFC822", self._messages[uid])]


class FakeSmtpClient:
    def __init__(self) -> None:
        self.sent_messages: list[EmailMessage] = []

    def send_message(self, message: EmailMessage) -> None:
        self.sent_messages.append(message)


def _build_rfc822(*, body: str, sender: str, subject: str) -> bytes:
    message = EmailMessage()
    message["From"] = sender
    message["To"] = "controller@example.com"
    message["Subject"] = subject
    message.set_content(body)
    return message.as_bytes()


@pytest.fixture
def fake_imap() -> FakeImapClient:
    return FakeImapClient.from_messages(
        valid_messages=["tests/fixtures/mail/valid_status.eml"],
        invalid_messages=["tests/fixtures/mail/quoted_old_command.eml"],
    )


@pytest.fixture
def fake_smtp() -> FakeSmtpClient:
    return FakeSmtpClient()


@pytest.fixture
def config(tmp_path: Path) -> Config:
    return build_test_config(tmp_path)
