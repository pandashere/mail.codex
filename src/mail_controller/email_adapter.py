from __future__ import annotations

from dataclasses import dataclass
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import parseaddr
import re
from typing import Any

from mail_controller.config import Config
from mail_controller.parser import ParseError, ParsedCommand, parse_email_command


_REQUEST_ID_RE = re.compile(r"^\s*request-id:\s*(\S+)\s*$", re.IGNORECASE | re.MULTILINE)


@dataclass(frozen=True)
class InboundMessage:
    request_id: str
    sender: str
    subject: str
    parsed_command: ParsedCommand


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
            raw = self._fetch_rfc822(uid)
            try:
                parsed = self._parse_if_command(raw)
            except ParseError as exc:
                self.send_reply(
                    to_address=self._extract_sender(raw),
                    subject=f"{self.config.subject_prefix} rejected",
                    body=f"rejected: {exc}",
                    request_id=self._best_effort_request_id(raw),
                )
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

    def _parse_if_command(self, raw: bytes) -> InboundMessage:
        message = BytesParser(policy=policy.default).parsebytes(raw)
        sender = parseaddr(message.get("From", ""))[1]
        subject = message.get("Subject", "")
        parsed = parse_email_command(
            raw_text=self._extract_plaintext(message),
            sender=sender,
            subject=subject,
            allowlisted_senders=set(self.config.allowed_senders),
            subject_prefix=self.config.subject_prefix,
            shared_secret=self.config.shared_secret,
        )
        return InboundMessage(
            request_id=parsed.request_id,
            sender=sender,
            subject=subject,
            parsed_command=parsed,
        )

    def _fetch_rfc822(self, uid: bytes) -> bytes:
        status, data = self.imap.fetch(uid, "(RFC822)")
        if status != "OK" or not data:
            return b""
        for part in data:
            if isinstance(part, tuple) and len(part) >= 2 and isinstance(part[1], bytes):
                return part[1]
        return b""

    def _extract_sender(self, raw: bytes) -> str:
        message = BytesParser(policy=policy.default).parsebytes(raw)
        return parseaddr(message.get("From", ""))[1]

    def _best_effort_request_id(self, raw: bytes) -> str | None:
        message = BytesParser(policy=policy.default).parsebytes(raw)
        match = _REQUEST_ID_RE.search(self._extract_plaintext(message))
        if match:
            return match.group(1)
        return None

    def _extract_plaintext(self, message: EmailMessage) -> str:
        if message.is_multipart():
            for part in message.walk():
                if part.get_content_type() == "text/plain" and part.get_content_disposition() != "attachment":
                    return part.get_content()
            return ""
        return message.get_content()
