from __future__ import annotations

import imaplib
from pathlib import Path
import smtplib
from typing import Any

from mail_controller.config import Config
from mail_controller.controller import Controller
from mail_controller.email_adapter import EmailAdapter
from mail_controller.runner import CodexRunner
from mail_controller.store import Store
import mail_controller.reporting as reporting


class MailControllerService:
    def __init__(
        self,
        *,
        config: Config,
        email_adapter: Any,
        controller: Any,
        store: Store,
        runner: Any,
        report_renderer: Any = reporting,
    ) -> None:
        self.config = config
        self.email_adapter = email_adapter
        self.controller = controller
        self.store = store
        self.runner = runner
        self.reporting = report_renderer

    def poll_once(self) -> None:
        for message in self.email_adapter.poll_once():
            envelope = self._message_envelope(message)
            parsed_command = self._message_command(message)
            try:
                result = self.controller.handle_inbound(envelope, parsed_command)
            except Exception as exc:
                self.email_adapter.send_reply(
                    to_address=str(envelope["sender"]),
                    subject=f"{self.config.subject_prefix} rejected",
                    body=self.reporting.render_reject(exc),
                    request_id=str(envelope["request_id"]),
                )
                self._mark_message_seen(envelope)
                continue

            command_name = self._command_name(parsed_command)
            if "final_report" in result:
                self.email_adapter.send_reply(
                    to_address=str(envelope["sender"]),
                    subject=f"{self.config.subject_prefix} report {command_name}",
                    body=self.reporting.render_reply(result["final_report"]),
                    request_id=str(envelope["request_id"]),
                )
                self._mark_message_seen(envelope)
                continue
            if self._is_reject_result(result):
                error_text = str(result.get("error") or result.get("status") or "rejected")
                self.email_adapter.send_reply(
                    to_address=str(envelope["sender"]),
                    subject=f"{self.config.subject_prefix} rejected",
                    body=self.reporting.render_reject(RuntimeError(error_text)),
                    request_id=str(envelope["request_id"]),
                )
                self._mark_message_seen(envelope)
                continue

            self.email_adapter.send_reply(
                to_address=str(envelope["sender"]),
                subject=f"{self.config.subject_prefix} accepted",
                body=self.reporting.render_ack(result),
                request_id=str(envelope["request_id"]),
            )
            self._mark_message_seen(envelope)

    def drain_running_executions(self) -> None:
        for execution in self.store.list_nonterminal_executions():
            if execution.state == "starting":
                continue
            if execution.pid is None or execution.process_group_id is None:
                continue
            outcome = self.runner.poll(execution)
            if outcome is None:
                continue
            report, command = self.controller.finalize_execution(execution, outcome)
            parsed_command = getattr(command, "parsed_command", {}) or {}
            command_name = str(parsed_command.get("cmd", "run"))
            self.email_adapter.send_reply(
                to_address=str(command.source_sender),
                subject=f"{self.config.subject_prefix} report {command_name}",
                body=self.reporting.render_reply(report),
                request_id=str(command.request_id),
            )

    @staticmethod
    def _message_envelope(message: Any) -> dict[str, Any]:
        if hasattr(message, "envelope"):
            return dict(getattr(message, "envelope"))
        return {
            "source_type": "mail",
            "sender": getattr(message, "sender"),
            "request_id": getattr(message, "request_id"),
            "message_id": f"msg-{getattr(message, 'request_id')}",
        }

    @staticmethod
    def _message_command(message: Any) -> dict[str, Any]:
        parsed_command = getattr(message, "parsed_command")
        if isinstance(parsed_command, dict):
            return parsed_command
        to_dict = getattr(parsed_command, "to_dict", None)
        if callable(to_dict):
            return to_dict()
        return {"cmd": str(getattr(parsed_command, "command", ""))}

    @staticmethod
    def _command_name(parsed_command: dict[str, Any]) -> str:
        command_name = str(parsed_command.get("cmd", "")).strip()
        return command_name or "run"

    @staticmethod
    def _is_reject_result(result: dict[str, Any]) -> bool:
        status = str(result.get("status", "")).strip()
        return status in {"rejected", "failed", "recovery_required"}

    def _mark_message_seen(self, envelope: dict[str, Any]) -> None:
        imap_uid = envelope.get("imap_uid")
        if imap_uid is None:
            return
        mark_seen = getattr(self.email_adapter, "mark_seen", None)
        if callable(mark_seen):
            mark_seen(str(imap_uid))


def build_service(config: Config) -> MailControllerService:
    store = Store(config.state_db_path)
    store.initialize()

    runner = CodexRunner(
        codex_bin=config.codex_bin,
        work_root=Path(config.runtime_dir),
    )
    controller = Controller(
        store=store,
        runner=runner,
        config=config,
    )

    imap_client = imaplib.IMAP4_SSL(config.imap_host, config.imap_port)
    if config.imap_user:
        imap_client.login(config.imap_user, config.imap_password)
    smtp_client = smtplib.SMTP_SSL(config.smtp_host, config.smtp_port)
    if config.smtp_user:
        smtp_client.login(config.smtp_user, config.smtp_password)

    email_adapter = EmailAdapter(
        config=config,
        imap_client=imap_client,
        smtp_client=smtp_client,
    )
    return MailControllerService(
        config=config,
        email_adapter=email_adapter,
        controller=controller,
        store=store,
        runner=runner,
    )
