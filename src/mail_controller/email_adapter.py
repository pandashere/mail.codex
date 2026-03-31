from __future__ import annotations

from dataclasses import dataclass
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import parseaddr
import re
from typing import Any

from mail_controller.config import Config
from mail_controller.parser import (
    ENVELOPE_START,
    ParseError,
    extract_first_nonempty_plaintext_block,
    parse_email_command,
)


_REQUEST_ID_RE = re.compile(r"^\s*request-id:\s*(\S+)\s*$", re.IGNORECASE | re.MULTILINE)


class TransportError(RuntimeError):
    """Raised when an IMAP transport operation fails."""


@dataclass(frozen=True)
class InboundMessage:
    envelope: dict[str, str]
    subject: str
    parsed_command: dict[str, Any]

    @property
    def request_id(self) -> str:
        return self.envelope["request_id"]

    @property
    def sender(self) -> str:
        return self.envelope["sender"]


class EmailAdapter:
    def __init__(self, *, config: Config, imap_client: Any, smtp_client: Any) -> None:
        self.config = config
        self.imap = imap_client
        self.smtp = smtp_client

    def poll_once(self) -> list[InboundMessage]:
        self.imap.select(self.config.imap_folder)
        _, data = self.imap.search(None, "UNSEEN")
        messages: list[InboundMessage] = []
        if not data:
            return messages

        for uid in data[0].split():
            try:
                raw = self._fetch_rfc822(uid)
            except TransportError:
                continue
            message = BytesParser(policy=policy.default).parsebytes(raw)
            plaintext = self._extract_plaintext(message)
            if not self._has_top_level_envelope(plaintext):
                continue
            try:
                parsed = self._parse_if_command(message, plaintext, uid)
            except ParseError as exc:
                if self._should_reject_parse_error(message):
                    self.send_reply(
                        to_address=parseaddr(message.get("From", ""))[1],
                        subject=f"{self.config.subject_prefix} rejected",
                        body=f"rejected: {exc}",
                        request_id=self._best_effort_request_id(plaintext),
                    )
                    self.mark_seen(uid)
                continue
            messages.append(parsed)
        return messages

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

    def _parse_if_command(self, message: EmailMessage, plaintext: str, uid: bytes) -> InboundMessage:
        sender = parseaddr(message.get("From", ""))[1]
        subject = message.get("Subject", "")
        parsed = parse_email_command(
            raw_text=plaintext,
            sender=sender,
            subject=subject,
            allowlisted_senders=set(self.config.allowed_senders),
            subject_prefix=self.config.subject_prefix,
            shared_secret=self.config.shared_secret,
        )
        return InboundMessage(
            envelope={
                "source_type": "mail",
                "sender": sender,
                "request_id": parsed.request_id,
                "message_id": self._message_id(message, uid),
                "imap_uid": uid.decode(errors="ignore"),
            },
            subject=subject,
            parsed_command=parsed.to_dict(),
        )

    def _fetch_rfc822(self, uid: bytes) -> bytes:
        status, data = self.imap.fetch(uid, "(RFC822)")
        if status != "OK" or not data:
            raise TransportError(f"failed to fetch uid={uid.decode(errors='ignore')}")
        for part in data:
            if isinstance(part, tuple) and len(part) >= 2 and isinstance(part[1], bytes):
                return part[1]
        raise TransportError(f"missing RFC822 payload for uid={uid.decode(errors='ignore')}")

    def _best_effort_request_id(self, plaintext: str) -> str | None:
        match = _REQUEST_ID_RE.search(plaintext)
        if match:
            return match.group(1)
        return None

    def _message_id(self, message: EmailMessage, uid: bytes) -> str:
        header_value = str(message.get("Message-ID", "")).strip()
        if header_value:
            return header_value
        return uid.decode(errors="ignore")

    def _extract_plaintext(self, message: EmailMessage) -> str:
        if message.is_multipart():
            for part in message.walk():
                if part.get_content_type() == "text/plain" and part.get_content_disposition() != "attachment":
                    return part.get_content()
            return ""
        return message.get_content()

    def _should_reject_parse_error(self, message: EmailMessage) -> bool:
        sender = parseaddr(message.get("From", ""))[1]
        if sender not in self.config.allowed_senders:
            return False
        return True

    def _has_top_level_envelope(self, plaintext: str) -> bool:
        first_block = extract_first_nonempty_plaintext_block(plaintext).lstrip()
        return first_block.startswith(ENVELOPE_START)

    def mark_seen(self, imap_uid: str) -> None:
        self.imap.store(imap_uid, "+FLAGS.SILENT", "(\\Seen)")
