from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

ENVELOPE_START = "[codex-command]"
ENVELOPE_END = "[/codex-command]"
_ALLOWED_FIELDS = {"request-id", "cmd", "task", "cwd", "session", "token", "prompt"}


class ParseError(Exception):
    """Raised when an inbound mail command cannot be parsed or is invalid."""


@dataclass(frozen=True)
class ParsedCommand:
    request_id: str
    command: str
    command_args: tuple[str, ...]
    task_name: str | None
    cwd: str | None
    session_id: str | None
    prompt: str


def parse_email_command(
    raw_text: str,
    sender: str,
    subject: str,
    allowlisted_senders: set[str],
    subject_prefix: str,
    shared_secret: str,
) -> ParsedCommand:
    if sender not in allowlisted_senders:
        raise ParseError("sender not allowed")
    if subject_prefix not in subject:
        raise ParseError("missing subject prefix")

    first_block = extract_first_nonempty_plaintext_block(raw_text)
    if not first_block:
        raise ParseError("missing command envelope")
    first_block = first_block.strip()
    if not first_block.startswith(ENVELOPE_START):
        raise ParseError("missing command envelope")

    fields = parse_key_value_block(first_block)
    token = _require_field(fields, "token")
    if token != shared_secret:
        raise ParseError("invalid token")

    reject_unknown_fields(fields, allowed=_ALLOWED_FIELDS)
    return validate_command_fields(fields)


def extract_first_nonempty_plaintext_block(raw_text: str) -> str:
    normalized = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    lines = normalized.split("\n")

    blocks: list[list[str]] = []
    current_block: list[str] = []
    for line in lines:
        if not line.strip():
            if current_block:
                blocks.append(current_block)
                current_block = []
            continue
        current_block.append(line)
    if current_block:
        blocks.append(current_block)

    for block in blocks:
        unquoted = [line for line in block if not _is_quoted_line(line)]
        if not unquoted:
            continue
        return "\n".join(unquoted)

    return ""


def reject_unknown_fields(fields: dict[str, str], allowed: set[str]) -> None:
    unexpected = set(fields) - allowed
    if unexpected:
        raise ParseError(f"unknown command fields: {', '.join(sorted(unexpected))}")


def parse_key_value_block(block: str) -> dict[str, str]:
    lines = block.split("\n")
    if not lines:
        raise ParseError("empty command envelope")
    if lines[0].strip() != ENVELOPE_START:
        raise ParseError("invalid command envelope start")

    fields: dict[str, str] = {}
    current_key = None
    current_value_lines: list[str] = []
    found_end = False

    for raw_line in lines[1:]:
        line = raw_line.strip()
        if not line:
            if current_key is not None:
                current_value_lines.append("")
            continue
        if line == ENVELOPE_END:
            found_end = True
            break

        if current_key != "prompt" and ":" in line:
            key_part, remainder = line.split(":", 1)
            candidate = key_part.strip().lower()
            if not candidate:
                raise ParseError("empty field name")
            _flush_field(fields, current_key, current_value_lines)
            current_key = candidate
            current_value_lines = []
            remainder = remainder.strip()
            if remainder:
                current_value_lines.append(remainder)
            continue

        if current_key is None:
            raise ParseError("malformed command envelope")
        current_value_lines.append(line)

    if not found_end:
        raise ParseError("missing command envelope end")
    _flush_field(fields, current_key, current_value_lines)
    return fields


def validate_command_fields(fields: dict[str, str]) -> ParsedCommand:
    request_id = _require_field(fields, "request-id")
    cmd_value = _require_field(fields, "cmd")

    parts = cmd_value.split()
    if not parts:
        raise ParseError("cmd value empty")
    command = parts[0]
    command_args = tuple(parts[1:])

    prompt = fields.get("prompt", "").rstrip()

    return ParsedCommand(
        request_id=request_id,
        command=command,
        command_args=command_args,
        task_name=_optional_field(fields, "task"),
        cwd=_optional_field(fields, "cwd"),
        session_id=_optional_field(fields, "session"),
        prompt=prompt,
    )


def _flush_field(
    fields: dict[str, str],
    current_key: str | None,
    current_value_lines: Iterable[str],
) -> None:
    if not current_key:
        return
    value = "\n".join(current_value_lines).strip()
    fields[current_key] = value


def _require_field(fields: dict[str, str], name: str) -> str:
    value = fields.get(name)
    if not value:
        raise ParseError(f"{name} is required")
    return value.strip()


def _optional_field(fields: dict[str, str], name: str) -> str | None:
    value = fields.get(name)
    if not value:
        return None
    normalized = value.strip()
    return normalized or None


def _is_quoted_line(line: str) -> bool:
    stripped = line.lstrip()
    return stripped.startswith(">") or stripped.startswith("|")
