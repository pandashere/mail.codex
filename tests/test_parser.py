from pathlib import Path

import pytest

from mail_controller.parser import ParseError, parse_email_command


def test_parse_valid_top_level_command_block():
    payload = Path("tests/fixtures/mail/valid_status.eml").read_text()
    parsed = parse_email_command(
        payload,
        sender="ops@example.com",
        subject="status [codex]",
        allowlisted_senders={"ops@example.com"},
        subject_prefix="[codex]",
        shared_secret="s3cr3t",
    )
    assert parsed.command == "status"
    assert parsed.request_id == "req-100"


def test_reject_invalid_subject_prefix():
    payload = Path("tests/fixtures/mail/valid_status.eml").read_text()
    with pytest.raises(ParseError):
        parse_email_command(
            payload,
            sender="ops@example.com",
            subject="status",
            allowlisted_senders={"ops@example.com"},
            subject_prefix="[codex]",
            shared_secret="s3cr3t",
        )


def test_reject_quoted_old_command_block():
    payload = Path("tests/fixtures/mail/quoted_old_command.eml").read_text()
    with pytest.raises(ParseError):
        parse_email_command(
            payload,
            sender="ops@example.com",
            subject="status [codex]",
            allowlisted_senders={"ops@example.com"},
            subject_prefix="[codex]",
            shared_secret="s3cr3t",
        )


def test_reject_unknown_extra_fields():
    payload = "[codex-command]\nrequest-id: req-101\ncmd: status\nfoo: bar\ntoken: s3cr3t\n[/codex-command]"
    with pytest.raises(ParseError):
        parse_email_command(
            payload,
            sender="ops@example.com",
            subject="status [codex]",
            allowlisted_senders={"ops@example.com"},
            subject_prefix="[codex]",
            shared_secret="s3cr3t",
        )
