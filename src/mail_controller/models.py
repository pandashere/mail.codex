from __future__ import annotations

from dataclasses import dataclass


EXECUTION_STATUS_VALUES = frozenset(
    {"completed", "interrupted", "failed", "timed_out", "lost", "blocked"}
)
REPORT_SOURCE_VALUES = frozenset({"codex_final", "controller_fallback"})
REQUIRED_FIELDS = (
    "execution_status",
    "report_source",
    "bootstrap_skill_loaded",
    "summary",
    "current_task",
    "current_session",
    "cwd",
    "last_known_action",
    "artifacts_or_changes",
    "next_recommended_action",
    "needs_attention",
)


def _require_string(payload: dict, field_name: str) -> str:
    value = payload[field_name]
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string")
    return value


def _require_boolean(payload: dict, field_name: str) -> bool:
    value = payload[field_name]
    if type(value) is not bool:
        raise ValueError(f"{field_name} must be a boolean")
    return value


def _require_string_list(payload: dict, field_name: str) -> tuple[str, ...]:
    value = payload[field_name]
    if not isinstance(value, list):
        raise ValueError(f"{field_name} must be a list of strings")
    if not all(isinstance(item, str) for item in value):
        raise ValueError(f"{field_name} must contain only strings")
    return tuple(value)


@dataclass(frozen=True)
class FinalReport:
    execution_status: str
    report_source: str
    bootstrap_skill_loaded: bool
    summary: str
    current_task: str
    current_session: str
    cwd: str
    last_known_action: str
    artifacts_or_changes: tuple[str, ...]
    next_recommended_action: tuple[str, ...]
    needs_attention: bool

    @classmethod
    def from_dict(cls, payload: dict) -> "FinalReport":
        if not isinstance(payload, dict):
            raise ValueError("payload must be a dict")

        if "bootstrap_skill_loaded" not in payload:
            raise ValueError("bootstrap_skill_loaded is required")

        missing_fields = [field for field in REQUIRED_FIELDS if field not in payload]
        if missing_fields:
            raise ValueError(f"{missing_fields[0]} is required")

        unexpected_fields = sorted(set(payload.keys()) - set(REQUIRED_FIELDS))
        if unexpected_fields:
            raise ValueError(f"unexpected fields: {', '.join(unexpected_fields)}")

        execution_status = _require_string(payload, "execution_status")
        if execution_status not in EXECUTION_STATUS_VALUES:
            raise ValueError("execution_status must be a valid enum value")

        report_source = _require_string(payload, "report_source")
        if report_source not in REPORT_SOURCE_VALUES:
            raise ValueError("report_source must be a valid enum value")

        return cls(
            execution_status=execution_status,
            report_source=report_source,
            bootstrap_skill_loaded=_require_boolean(payload, "bootstrap_skill_loaded"),
            summary=_require_string(payload, "summary"),
            current_task=_require_string(payload, "current_task"),
            current_session=_require_string(payload, "current_session"),
            cwd=_require_string(payload, "cwd"),
            last_known_action=_require_string(payload, "last_known_action"),
            artifacts_or_changes=_require_string_list(payload, "artifacts_or_changes"),
            next_recommended_action=_require_string_list(
                payload, "next_recommended_action"
            ),
            needs_attention=_require_boolean(payload, "needs_attention"),
        )
