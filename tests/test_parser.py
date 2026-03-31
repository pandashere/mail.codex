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


def test_prompt_preserves_blank_lines_indentation_and_quoted_lines():
    payload = (
        "[codex-command]\n"
        "request-id: req-102\n"
        "cmd: status\n"
        "token: s3cr3t\n"
        "prompt:\n"
        "line one\n"
        "\n"
        "    indented line\n"
        "> quoted line\n"
        "| pipe line\n"
        "task: prompt-task\n"
        "final note\n"
        "[/codex-command]\n"
    )
    parsed = parse_email_command(
        payload,
        sender="ops@example.com",
        subject="status [codex]",
        allowlisted_senders={"ops@example.com"},
        subject_prefix="[codex]",
        shared_secret="s3cr3t",
    )
    expected_prompt = "line one\n\n    indented line\n> quoted line\n| pipe line\ntask: prompt-task\nfinal note"
    assert parsed.prompt == expected_prompt


def test_token_matching_requires_exact_text():
    payload = (
        "[codex-command]\n"
        "request-id: req-103\n"
        "cmd: status\n"
        "token:  s3cr3t  \n"
        "[/codex-command]\n"
    )
    with pytest.raises(ParseError):
        parse_email_command(
            payload,
            sender="ops@example.com",
            subject="status [codex]",
            allowlisted_senders={"ops@example.com"},
            subject_prefix="[codex]",
            shared_secret="s3cr3t",
        )


def test_reject_duplicate_field_names():
    payload = (
        "[codex-command]\n"
        "request-id: req-104\n"
        "cmd: status\n"
        "cmd: list-sessions\n"
        "token: s3cr3t\n"
        "[/codex-command]\n"
    )
    with pytest.raises(ParseError):
        parse_email_command(
            payload,
            sender="ops@example.com",
            subject="status [codex]",
            allowlisted_senders={"ops@example.com"},
            subject_prefix="[codex]",
            shared_secret="s3cr3t",
        )


def test_reject_multiline_non_prompt_field():
    payload = (
        "[codex-command]\n"
        "request-id: req-106\n"
        "continuation line\n"
        "cmd: status\n"
        "token: s3cr3t\n"
        "[/codex-command]\n"
    )
    with pytest.raises(ParseError):
        parse_email_command(
            payload,
            sender="ops@example.com",
            subject="status [codex]",
            allowlisted_senders={"ops@example.com"},
            subject_prefix="[codex]",
            shared_secret="s3cr3t",
        )


def test_reject_command_after_known_wrapper_lines():
    payload = (
        "-- \n"
        "Forwarded message:\n"
        "On Tue, Ops <ops@example.com> wrote:\n"
        "[codex-command]\n"
        "request-id: req-107\n"
        "cmd: status\n"
        "token: s3cr3t\n"
        "[/codex-command]\n"
    )
    with pytest.raises(ParseError):
        parse_email_command(
            payload,
            sender="ops@example.com",
            subject="status [codex]",
            allowlisted_senders={"ops@example.com"},
            subject_prefix="[codex]",
            shared_secret="s3cr3t",
        )


def test_reject_pipe_prefixed_text_before_envelope():
    payload = (
        "| summary of previous command\n"
        "\n"
        "[codex-command]\n"
        "request-id: req-500\n"
        "cmd: status\n"
        "token: s3cr3t\n"
        "[/codex-command]\n"
    )
    with pytest.raises(ParseError):
        parse_email_command(
            payload,
            sender="ops@example.com",
            subject="status [codex]",
            allowlisted_senders={"ops@example.com"},
            subject_prefix="[codex]",
            shared_secret="s3cr3t",
        )


def test_reject_sent_from_staging_before_envelope():
    payload = (
        "Sent from staging controller\n"
        "\n"
        "[codex-command]\n"
        "request-id: req-501\n"
        "cmd: status\n"
        "token: s3cr3t\n"
        "[/codex-command]\n"
    )
    with pytest.raises(ParseError):
        parse_email_command(
            payload,
            sender="ops@example.com",
            subject="status [codex]",
            allowlisted_senders={"ops@example.com"},
            subject_prefix="[codex]",
            shared_secret="s3cr3t",
        )


def test_reject_sent_from_my_desk_before_envelope():
    payload = (
        "Sent from my desk\n"
        "\n"
        "[codex-command]\n"
        "request-id: req-502\n"
        "cmd: status\n"
        "token: s3cr3t\n"
        "[/codex-command]\n"
    )
    with pytest.raises(ParseError):
        parse_email_command(
            payload,
            sender="ops@example.com",
            subject="status [codex]",
            allowlisted_senders={"ops@example.com"},
            subject_prefix="[codex]",
            shared_secret="s3cr3t",
        )


def test_reject_get_outlook_staging_before_envelope():
    payload = (
        "Get Outlook for staging rollout\n"
        "\n"
        "[codex-command]\n"
        "request-id: req-503\n"
        "cmd: status\n"
        "token: s3cr3t\n"
        "[/codex-command]\n"
    )
    with pytest.raises(ParseError):
        parse_email_command(
            payload,
            sender="ops@example.com",
            subject="status [codex]",
            allowlisted_senders={"ops@example.com"},
            subject_prefix="[codex]",
            shared_secret="s3cr3t",
        )


def test_reject_proton_mail_staging_rollout_before_envelope():
    payload = (
        "Sent with Proton Mail staging rollout\n"
        "\n"
        "[codex-command]\n"
        "request-id: req-503a\n"
        "cmd: status\n"
        "token: s3cr3t\n"
        "[/codex-command]\n"
    )
    with pytest.raises(ParseError):
        parse_email_command(
            payload,
            sender="ops@example.com",
            subject="status [codex]",
            allowlisted_senders={"ops@example.com"},
            subject_prefix="[codex]",
            shared_secret="s3cr3t",
        )


@pytest.mark.parametrize(
    "footer",
    [
        "Sent from my iPhone",
        "Get Outlook for iOS",
        "Sent with Proton Mail",
    ],
)
def test_parse_command_after_signature_footer(footer):
    payload = (
        f"{footer}\n"
        "\n"
        "[codex-command]\n"
        "request-id: req-sig\n"
        "cmd: status\n"
        "token: s3cr3t\n"
        "[/codex-command]\n"
    )
    parsed = parse_email_command(
        payload,
        sender="ops@example.com",
        subject="status [codex]",
        allowlisted_senders={"ops@example.com"},
        subject_prefix="[codex]",
        shared_secret="s3cr3t",
    )
    assert parsed.command == "status"


@pytest.mark.parametrize("field", ["task", "cwd", "session"])
def test_reject_blank_optional_fields(field):
    payload = (
        "[codex-command]\n"
        "request-id: req-blank\n"
        "cmd: status\n"
        f"{field}:    \n"
        "token: s3cr3t\n"
        "[/codex-command]\n"
    )
    with pytest.raises(ParseError):
        parse_email_command(
            payload,
            sender="ops@example.com",
            subject="status [codex]",
            allowlisted_senders={"ops@example.com"},
            subject_prefix="[codex]",
            shared_secret="s3cr3t",
        )


def test_prompt_suffix_field_lines_rejected():
    payload = (
        "[codex-command]\n"
        "request-id: req-109\n"
        "cmd: status\n"
        "token: s3cr3t\n"
        "prompt:\n"
        "line\n"
        "session: sess-1\n"
        "[/codex-command]\n"
    )
    with pytest.raises(ParseError):
        parse_email_command(
            payload,
            sender="ops@example.com",
            subject="status [codex]",
            allowlisted_senders={"ops@example.com"},
            subject_prefix="[codex]",
            shared_secret="s3cr3t",
        )


def test_prompt_suffix_allows_indented_field_line():
    payload = (
        "[codex-command]\n"
        "request-id: req-200\n"
        "cmd: status\n"
        "token: s3cr3t\n"
        "prompt:\n"
        "some direction\n"
        "    session: keep-this-as-text\n"
        "[/codex-command]\n"
    )
    parsed = parse_email_command(
        payload,
        sender="ops@example.com",
        subject="status [codex]",
        allowlisted_senders={"ops@example.com"},
        subject_prefix="[codex]",
        shared_secret="s3cr3t",
    )
    assert parsed.prompt.endswith("    session: keep-this-as-text")


def test_prompt_accepts_indented_envelope_end_in_prompt():
    payload = (
        "[codex-command]\n"
        "request-id: req-prompt-indent\n"
        "cmd: status\n"
        "token: s3cr3t\n"
        "prompt:\n"
        "do something important\n"
        "    [/codex-command]\n"
        "notes after indent\n"
        "[/codex-command]\n"
    )
    parsed = parse_email_command(
        payload,
        sender="ops@example.com",
        subject="status [codex]",
        allowlisted_senders={"ops@example.com"},
        subject_prefix="[codex]",
        shared_secret="s3cr3t",
    )
    assert "    [/codex-command]" in parsed.prompt

def test_prompt_suffix_before_quoted_tail_lines_rejected():
    payload = (
        "[codex-command]\n"
        "request-id: req-110\n"
        "cmd: status\n"
        "token: s3cr3t\n"
        "prompt:\n"
        "check state\n"
        "session: sess-2\n"
        "> quoted footnote\n"
        "[/codex-command]\n"
    )
    with pytest.raises(ParseError):
        parse_email_command(
            payload,
            sender="ops@example.com",
            subject="status [codex]",
            allowlisted_senders={"ops@example.com"},
            subject_prefix="[codex]",
            shared_secret="s3cr3t",
        )


@pytest.mark.parametrize(
    "signature_line",
    [
        "Sent from my iPhone",
        "Sent from my iPad",
        "Sent with Proton Mail",
    ],
)
def test_prompt_suffix_allows_signature_only_tail(signature_line):
    payload = (
        "[codex-command]\n"
        "request-id: req-111\n"
        "cmd: status\n"
        "token: s3cr3t\n"
        "prompt:\n"
        "check before footer\n"
        f"{signature_line}\n"
        "[/codex-command]\n"
    )
    parsed = parse_email_command(
        payload,
        sender="ops@example.com",
        subject="status [codex]",
        allowlisted_senders={"ops@example.com"},
        subject_prefix="[codex]",
        shared_secret="s3cr3t",
    )
    assert parsed.prompt.endswith(signature_line)


@pytest.mark.parametrize(
    "signature_line",
    [
        "Sent from my iPhone",
        "Sent from my iPad",
        "Sent with Proton Mail",
    ],
)
def test_prompt_suffix_rejects_suffix_before_signature(signature_line):
    payload = (
        "[codex-command]\n"
        "request-id: req-112\n"
        "cmd: status\n"
        "token: s3cr3t\n"
        "prompt:\n"
        "check before footer\n"
        "session: hidden-session\n"
        f"{signature_line}\n"
        "[/codex-command]\n"
    )
    with pytest.raises(ParseError):
        parse_email_command(
            payload,
            sender="ops@example.com",
            subject="status [codex]",
            allowlisted_senders={"ops@example.com"},
            subject_prefix="[codex]",
            shared_secret="s3cr3t",
        )

def test_parsed_command_to_dict_returns_primitives():
    payload = (
        "[codex-command]\n"
        "request-id: req-108\n"
        "cmd: status verbose\n"
        "task: mail-controller\n"
        "cwd: /tmp/mail-controller\n"
        "token: s3cr3t\n"
        "prompt:\n"
        "check status\n"
        "[/codex-command]\n"
    )
    parsed = parse_email_command(
        payload,
        sender="ops@example.com",
        subject="status [codex]",
        allowlisted_senders={"ops@example.com"},
        subject_prefix="[codex]",
        shared_secret="s3cr3t",
    )
    as_dict = parsed.to_dict()
    assert as_dict == {
        "request-id": "req-108",
        "cmd": "status verbose",
        "task": "mail-controller",
        "cwd": "/tmp/mail-controller",
        "prompt": "check status",
    }
    assert "session" not in as_dict


def test_prompt_suffix_allows_outlook_footer_only_tail():
    payload = (
        "[codex-command]\n"
        "request-id: req-113\n"
        "cmd: status\n"
        "token: s3cr3t\n"
        "prompt:\n"
        "check before footer\n"
        "Get Outlook for iOS\n"
        "[/codex-command]\n"
    )
    parsed = parse_email_command(
        payload,
        sender="ops@example.com",
        subject="status [codex]",
        allowlisted_senders={"ops@example.com"},
        subject_prefix="[codex]",
        shared_secret="s3cr3t",
    )
    assert parsed.prompt.endswith("Get Outlook for iOS")


def test_prompt_suffix_rejects_suffix_before_outlook_footer():
    payload = (
        "[codex-command]\n"
        "request-id: req-114\n"
        "cmd: status\n"
        "token: s3cr3t\n"
        "prompt:\n"
        "check before footer\n"
        "session: hidden-session\n"
        "Get Outlook for iOS\n"
        "[/codex-command]\n"
    )
    with pytest.raises(ParseError):
        parse_email_command(
            payload,
            sender="ops@example.com",
            subject="status [codex]",
            allowlisted_senders={"ops@example.com"},
            subject_prefix="[codex]",
            shared_secret="s3cr3t",
        )


def test_reject_indented_command_block_start():
    payload = (
        "   [codex-command]\n"
        "request-id: req-115\n"
        "cmd: status\n"
        "token: s3cr3t\n"
        "[/codex-command]\n"
    )
    with pytest.raises(ParseError):
        parse_email_command(
            payload,
            sender="ops@example.com",
            subject="status [codex]",
            allowlisted_senders={"ops@example.com"},
            subject_prefix="[codex]",
            shared_secret="s3cr3t",
        )


def test_reject_indented_non_prompt_field():
    payload = (
        "[codex-command]\n"
        " request-id: req-116\n"
        "cmd: status\n"
        "token: s3cr3t\n"
        "[/codex-command]\n"
    )
    with pytest.raises(ParseError):
        parse_email_command(
            payload,
            sender="ops@example.com",
            subject="status [codex]",
            allowlisted_senders={"ops@example.com"},
            subject_prefix="[codex]",
            shared_secret="s3cr3t",
        )
