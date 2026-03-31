from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Iterable

ENVELOPE_START = "[codex-command]"
ENVELOPE_END = "[/codex-command]"
_ALLOWED_FIELDS = {"request-id", "cmd", "task", "cwd", "session", "token", "prompt"}
_PROMPT_SUFFIX_FIELDS = {"request-id", "cmd", "task", "cwd", "session", "token"}
_SIGNATURE_LINE_RE = re.compile(
    r"^(?:sent from my iphone|sent from my ipad|sent with proton mail)$",
    re.I,
)
_FOOTER_LINE_RE = re.compile(r"^get outlook for ios$", re.I)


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

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "request-id": self.request_id,
            "cmd": " ".join([self.command, *self.command_args]) if self.command_args else self.command,
        }
        if self.task_name:
            result["task"] = self.task_name
        if self.cwd:
            result["cwd"] = self.cwd
        if self.session_id:
            result["session"] = self.session_id
        if self.prompt:
            result["prompt"] = self.prompt
        return result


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
    first_block = first_block.rstrip()
    first_line = first_block.split("\n", 1)[0]
    if _has_leading_whitespace(first_line) or first_line.rstrip() != ENVELOPE_START:
        raise ParseError("missing command envelope")

    fields = parse_key_value_block(first_block)
    token = _require_field(fields, "token", strip=False)
    if token != shared_secret:
        raise ParseError("invalid token")

    reject_unknown_fields(fields, allowed=_ALLOWED_FIELDS)
    return validate_command_fields(fields)


def extract_first_nonempty_plaintext_block(raw_text: str) -> str:
    normalized = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    lines = normalized.split("\n")

    first_block_start = None
    for index, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            continue
        if _is_signature_line(line):
            continue
        if _is_wrapper_line(line):
            first_block_start = index
            break
        if _is_preamble_line(line):
            continue
        if _is_quoted_line(line):
            continue
        first_block_start = index
        break

    if first_block_start is None:
        return ""

    block_lines: list[str] = []
    for line in lines[first_block_start:]:
        block_lines.append(line)
        if line.strip() == ENVELOPE_END and not _has_leading_whitespace(line):
            break

    return "\n".join(block_lines)


def reject_unknown_fields(fields: dict[str, str], allowed: set[str]) -> None:
    unexpected = set(fields) - allowed
    if unexpected:
        raise ParseError(f"unknown command fields: {', '.join(sorted(unexpected))}")


def parse_key_value_block(block: str) -> dict[str, str]:
    lines = block.split("\n")
    if not lines:
        raise ParseError("empty command envelope")
    first_line = lines[0]
    if _has_leading_whitespace(first_line) or first_line.rstrip() != ENVELOPE_START:
        raise ParseError("invalid command envelope start")

    fields: dict[str, str] = {}
    current_key = None
    current_value_lines: list[str] = []
    found_end = False
    seen_fields: set[str] = set()

    for raw_line in lines[1:]:
        line = raw_line.rstrip("\r")
        stripped = line.strip()
        if not stripped:
            if current_key == "prompt":
                current_value_lines.append(line)
                continue
            if current_key is None:
                continue
            raise ParseError("non-prompt fields must be single-line")
        if stripped == ENVELOPE_END:
            if _has_leading_whitespace(line):
                if current_key == "prompt":
                    current_value_lines.append(line)
                    continue
                raise ParseError("command envelope end must start at column 0")
            found_end = True
            break

        if current_key == "prompt":
            current_value_lines.append(line)
            continue

        if _has_leading_whitespace(line):
            raise ParseError("non-prompt fields must start at column 0")

        candidate_line = line
        colon_index = candidate_line.find(":")
        if colon_index != -1:
            key_part = candidate_line[:colon_index]
            candidate = key_part.strip().lower()
            remainder = candidate_line[colon_index + 1 :]
            if candidate in _ALLOWED_FIELDS:
                if candidate in seen_fields:
                    raise ParseError(f"duplicate field: {candidate}")
                _flush_field(fields, current_key, current_value_lines)
                current_key = candidate
                current_value_lines = []
                seen_fields.add(candidate)
                if remainder and remainder[0].isspace():
                    remainder = remainder[1:]
                if remainder:
                    current_value_lines.append(remainder)
                continue
            raise ParseError(f"unknown command field: {candidate}")

        raise ParseError("non-prompt fields must be single-line")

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

    prompt = fields.get("prompt", "")
    _reject_prompt_suffix(prompt)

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
    raw_value = "\n".join(current_value_lines)
    if current_key in {"prompt", "token"}:
        value = raw_value
    else:
        value = raw_value.strip()
    fields[current_key] = value


def _require_field(fields: dict[str, str], name: str, *, strip: bool = True) -> str:
    value = fields.get(name)
    if value is None:
        raise ParseError(f"{name} is required")
    if strip:
        normalized = value.strip()
        if not normalized:
            raise ParseError(f"{name} is required")
        return normalized
    if value == "":
        raise ParseError(f"{name} is required")
    return value


def _optional_field(fields: dict[str, str], name: str) -> str | None:
    value = fields.get(name)
    if value is None:
        return None
    normalized = value.strip()
    if name in {"task", "cwd", "session"} and not normalized:
        raise ParseError(f"{name} is required")
    return normalized or None


def _is_quoted_line(line: str) -> bool:
    stripped = line.lstrip()
    return stripped.startswith(">")


def _has_leading_whitespace(line: str) -> bool:
    return len(line) != len(line.lstrip())


def _is_signature_line(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    if stripped == "--":
        return True
    if _FOOTER_LINE_RE.match(stripped):
        return True
    return bool(_SIGNATURE_LINE_RE.match(stripped))


def _reject_prompt_suffix(prompt: str) -> None:
    if not prompt:
        return
    lines = prompt.splitlines()
    index = len(lines) - 1
    while index >= 0:
        line = lines[index]
        if not line.strip():
            index -= 1
            continue
        clean = line.lstrip()
        if clean.startswith(">") or clean.startswith("|"):
            index -= 1
            continue
        if _is_signature_line(line):
            index -= 1
            continue
        if _has_leading_whitespace(line):
            break
        colon_index = clean.find(":")
        if colon_index != -1:
            key = clean[:colon_index].strip().lower()
            if key in _PROMPT_SUFFIX_FIELDS:
                raise ParseError("prompt ends with structured suffix")
        break


def _is_preamble_line(line: str) -> bool:
    stripped = line.strip()
    return stripped == "--" or stripped == "-- "


def _is_wrapper_line(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    lower = stripped.lower()
    if lower == "forwarded message:":
        return True
    return bool(re.match(r"^on .+ wrote:$", lower))
