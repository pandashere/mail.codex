from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

EXECUTION_CONTEXT_REQUIRED_FIELDS = (
    "command",
    "task",
    "session",
    "cwd",
    "mode",
    "risk_flags",
    "report_schema_path",
)


@dataclass(frozen=True)
class ExecutionContextPaths:
    execution_context_path: Path
    task_context_path: Path
    checkpoint_path: Path


def _require_string(payload: Mapping[str, Any], field_name: str) -> str:
    value = payload[field_name]
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string")
    return value


def _require_string_list(payload: Mapping[str, Any], field_name: str) -> list[str]:
    value = payload[field_name]
    if not isinstance(value, list):
        raise ValueError(f"{field_name} must be a list of strings")
    if not all(isinstance(item, str) for item in value):
        raise ValueError(f"{field_name} must contain only strings")
    return list(value)


def _validate_execution_context(payload: Mapping[str, Any]) -> dict[str, Any]:
    missing_fields = [
        field for field in EXECUTION_CONTEXT_REQUIRED_FIELDS if field not in payload
    ]
    if missing_fields:
        raise ValueError(f"{missing_fields[0]} is required")

    unexpected_fields = sorted(
        set(payload.keys()) - set(EXECUTION_CONTEXT_REQUIRED_FIELDS)
    )
    if unexpected_fields:
        raise ValueError(f"unexpected fields: {', '.join(unexpected_fields)}")

    return {
        "command": _require_string(payload, "command"),
        "task": _require_string(payload, "task"),
        "session": _require_string(payload, "session"),
        "cwd": _require_string(payload, "cwd"),
        "mode": _require_string(payload, "mode"),
        "risk_flags": _require_string_list(payload, "risk_flags"),
        "report_schema_path": _require_string(payload, "report_schema_path"),
    }


DEFAULT_TASK_CONTEXT_STUB = "# Task Context\n"


def write_execution_context(
    base_dir: Path,
    payload: Mapping[str, Any],
    *,
    task_context_text: str | None = None,
) -> ExecutionContextPaths:
    base_dir.mkdir(parents=True, exist_ok=True)

    execution_context_path = base_dir / "execution_context.json"
    task_context_path = base_dir / "task_context.md"
    checkpoint_path = base_dir / "checkpoint.md"

    validated_payload = _validate_execution_context(payload)

    execution_context_path.write_text(json.dumps(validated_payload, indent=2, sort_keys=True))
    if task_context_text is None:
        task_context_text = DEFAULT_TASK_CONTEXT_STUB
        should_write_task_context = not task_context_path.exists()
    else:
        should_write_task_context = True

    if should_write_task_context:
        task_context_path.write_text(task_context_text)
    checkpoint_path.write_text("# Checkpoint\n")

    return ExecutionContextPaths(
        execution_context_path=execution_context_path,
        task_context_path=task_context_path,
        checkpoint_path=checkpoint_path,
    )
