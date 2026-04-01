from __future__ import annotations

from email.message import EmailMessage
from pathlib import Path
import re
from types import SimpleNamespace
import textwrap

import pytest

from mail_controller.config import Config
from mail_controller.controller import Controller
from mail_controller.parser import ParseError, parse_email_command
from mail_controller.service import MailControllerService
from mail_controller.store import Store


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
        self._seen_uids: set[bytes] = set()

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
                message_id=f"<msg-{uid}@example.com>",
            )
            uid += 1
        for fixture_path in invalid_messages:
            payloads[str(uid).encode()] = _build_rfc822(
                body=Path(fixture_path).read_text(),
                sender="ops@example.com",
                subject="[codex] status",
                message_id=f"<msg-{uid}@example.com>",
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
        uids = b" ".join(uid for uid in self._messages.keys() if uid not in self._seen_uids)
        return "OK", [uids]

    def fetch(self, uid: bytes, query: str) -> tuple[str, list[tuple[bytes, bytes]]]:
        del query
        if uid not in self._messages:
            return "NO", []
        return "OK", [(b"RFC822", self._messages[uid])]

    def store(self, uid: str | bytes, command: str, flags: str) -> tuple[str, list[bytes | None]]:
        del flags
        uid_bytes = uid if isinstance(uid, bytes) else uid.encode()
        if command.startswith("+FLAGS"):
            self._seen_uids.add(uid_bytes)
        elif command.startswith("-FLAGS"):
            self._seen_uids.discard(uid_bytes)
        return "OK", [None]


class FakeSmtpClient:
    def __init__(self) -> None:
        self.sent_messages: list[EmailMessage] = []

    def send_message(self, message: EmailMessage) -> None:
        self.sent_messages.append(message)


def _build_rfc822(*, body: str, sender: str, subject: str, message_id: str | None = None) -> bytes:
    message = EmailMessage()
    message["From"] = sender
    message["To"] = "controller@example.com"
    message["Subject"] = subject
    if message_id:
        message["Message-ID"] = message_id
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


class _HarnessEmailAdapter:
    def __init__(self, *, config: Config, smtp: FakeSmtpClient) -> None:
        self.config = config
        self.smtp = smtp
        self._messages: list[SimpleNamespace] = []
        self._seen_uids: set[str] = set()
        self.marked_uids: list[str] = []

    def enqueue(self, *, body: str, sender: str, subject: str) -> None:
        normalized_body = textwrap.dedent(body).strip()
        try:
            parsed = parse_email_command(
                raw_text=normalized_body,
                sender=sender,
                subject=subject,
                allowlisted_senders=set(self.config.allowed_senders),
                subject_prefix=self.config.subject_prefix,
                shared_secret=self.config.shared_secret,
            )
        except ParseError as exc:
            request_id = _best_effort_request_id(normalized_body)
            self.send_reply(
                to_address=sender,
                subject=f"{self.config.subject_prefix} rejected",
                body=f"rejected: {exc}",
                request_id=request_id,
            )
            return
        self._messages.append(
            SimpleNamespace(
                envelope={
                    "source_type": "mail",
                    "sender": sender,
                    "request_id": parsed.request_id,
                    "message_id": f"msg-{parsed.request_id}",
                    "imap_uid": f"uid-{parsed.request_id}",
                },
                parsed_command=parsed.to_dict(),
            )
        )

    def poll_once(self) -> list[SimpleNamespace]:
        return [
            message
            for message in self._messages
            if str(message.envelope["imap_uid"]) not in self._seen_uids
        ]

    def send_reply(self, *, to_address: str, subject: str, body: str, request_id: str | None = None) -> None:
        message = EmailMessage()
        message["From"] = self.config.smtp_from
        message["To"] = to_address
        message["Subject"] = subject
        if request_id:
            message.set_content(f"request-id: {request_id}\n\n{body}")
        else:
            message.set_content(body)
        self.smtp.send_message(message)

    def mark_seen(self, imap_uid: str) -> None:
        self._seen_uids.add(imap_uid)
        self.marked_uids.append(imap_uid)


class _HarnessController:
    def __init__(self, controller: Controller) -> None:
        self._controller = controller
        self.force_error: Exception | None = None

    def handle_inbound(self, envelope, parsed_command):
        if self.force_error is not None:
            raise self.force_error
        return self._controller.handle_inbound(envelope, parsed_command)

    def finalize_execution(self, execution, outcome):
        return self._controller.finalize_execution(execution, outcome)


class _HarnessRunner:
    def __init__(self) -> None:
        self._polled_execution_ids: set[str] = set()

    def start(self, *, execution: object, session: object, prompt: str, schema_path: Path, output_path: Path):
        del execution, session, prompt, schema_path, output_path
        return SimpleNamespace(
            started=True,
            codex_thread_id="thread-fake",
            pid=111,
            process_group_id=222,
        )

    def resume(self, *, execution: object, session: object, prompt: str, output_path: Path):
        del execution, session, prompt, output_path
        return SimpleNamespace(
            started=True,
            codex_thread_id="thread-fake",
            pid=111,
            process_group_id=222,
        )

    def poll(self, execution: object):
        execution_id = str(getattr(execution, "execution_id"))
        if execution_id in self._polled_execution_ids:
            return None
        self._polled_execution_ids.add(execution_id)
        return {"exit_reason": "completed", "state": "ended"}

    def interrupt(self, execution: object, grace_seconds: float, hard_stop_seconds: float):
        del execution, grace_seconds, hard_stop_seconds
        return SimpleNamespace(exit_reason="interrupted")

    def capture_thread_id(self, started: object, *, default: str = "", timeout_seconds: float = 0.1) -> str:
        del timeout_seconds
        thread_id = getattr(started, "codex_thread_id", "") or ""
        if thread_id:
            return str(thread_id)
        return default

    def process_is_alive(self, execution: object) -> bool:
        del execution
        return False

    def kill_orphan(self, execution: object) -> bool:
        del execution
        return True


class _HarnessBootstrap:
    def verify_skill_installed(self, skill_dir: Path, skill_name: str) -> Path:
        del skill_dir, skill_name
        return Path("/tmp/mail-controller-execution/SKILL.md")

    def schema_path(self) -> Path:
        return Path("/tmp/final_report.schema.json")

    def build_bootstrap_prompt(
        self,
        *,
        skill_name: str,
        execution_context_path: Path,
        task_context_path: Path,
        checkpoint_path: Path,
    ) -> str:
        del execution_context_path, task_context_path, checkpoint_path
        return f"use-skill:{skill_name}"


class ServiceHarness:
    def __init__(
        self,
        service: MailControllerService,
        email_adapter: _HarnessEmailAdapter,
        smtp: FakeSmtpClient,
        controller: _HarnessController,
        store: Store,
    ) -> None:
        self.service = service
        self.email_adapter = email_adapter
        self.smtp = smtp
        self.controller = controller
        self.store = store

    def process_mail(self, body: str, sender: str = "ops@example.com", subject: str = "[codex] command") -> str:
        self.email_adapter.enqueue(body=body, sender=sender, subject=subject)
        self.service.poll_once()
        message = self.smtp.sent_messages[-1]
        return f"{message.get('Subject', '')}\n\n{message.get_content()}"

    def drain_running_executions(self) -> None:
        self.service.drain_running_executions()

    def process_mail_and_drain(
        self,
        body: str,
        sender: str = "ops@example.com",
        subject: str = "[codex] command",
    ) -> list[str]:
        accepted = self.process_mail(body, sender=sender, subject=subject)
        self.drain_running_executions()
        return [accepted, *[message.get_content() for message in self.smtp.sent_messages[-1:]]]


def _best_effort_request_id(body: str) -> str | None:
    match = re.search(r"^\s*request-id:\s*(\S+)\s*$", body, flags=re.IGNORECASE | re.MULTILINE)
    if match:
        return match.group(1)
    return None


@pytest.fixture
def service_harness(tmp_path: Path) -> ServiceHarness:
    cfg = build_test_config(tmp_path)
    store = Store(tmp_path / "state.db")
    store.initialize()
    runner = _HarnessRunner()
    real_controller = Controller(
        store=store,
        runner=runner,
        config=cfg,
        bootstrap=_HarnessBootstrap(),
    )
    wrapped_controller = _HarnessController(real_controller)
    smtp = FakeSmtpClient()
    email_adapter = _HarnessEmailAdapter(config=cfg, smtp=smtp)
    service = MailControllerService(
        config=cfg,
        email_adapter=email_adapter,
        controller=wrapped_controller,
        store=store,
        runner=runner,
    )
    return ServiceHarness(
        service=service,
        email_adapter=email_adapter,
        smtp=smtp,
        controller=wrapped_controller,
        store=store,
    )
