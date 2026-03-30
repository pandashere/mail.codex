from __future__ import annotations

from dataclasses import dataclass


FINAL_REPORT_REQUIRED_FIELDS = (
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
FINAL_REPORT_ENUMS = {
    "execution_status": (
        "completed",
        "interrupted",
        "failed",
        "timed_out",
        "lost",
        "blocked",
    ),
    "report_source": ("codex_final", "controller_fallback"),
}
FINAL_REPORT_ARRAY_FIELDS = (
    "artifacts_or_changes",
    "next_recommended_action",
)
FINAL_REPORT_BOOLEAN_FIELDS = (
    "bootstrap_skill_loaded",
    "needs_attention",
)
FINAL_REPORT_STRING_FIELDS = (
    "summary",
    "current_task",
    "current_session",
    "cwd",
    "last_known_action",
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


def _require_string_list(payload: dict, field_name: str) -> list[str]:
    value = payload[field_name]
    if not isinstance(value, list):
        raise ValueError(f"{field_name} must be a list of strings")
    if not all(isinstance(item, str) for item in value):
        raise ValueError(f"{field_name} must contain only strings")
    return list(value)


def _validate_enum(payload: dict, field_name: str) -> str:
    value = _require_string(payload, field_name)
    if value not in FINAL_REPORT_ENUMS[field_name]:
        raise ValueError(f"{field_name} must be a valid enum value")
    return value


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
    artifacts_or_changes: list[str]
    next_recommended_action: list[str]
    needs_attention: bool

    @classmethod
    def from_dict(cls, payload: dict) -> "FinalReport":
        if not isinstance(payload, dict):
            raise ValueError("payload must be a dict")

        if "bootstrap_skill_loaded" not in payload:
            raise ValueError("bootstrap_skill_loaded is required")

        missing_fields = [
            field for field in FINAL_REPORT_REQUIRED_FIELDS if field not in payload
        ]
        if missing_fields:
            raise ValueError(f"{missing_fields[0]} is required")

        unexpected_fields = sorted(
            set(payload.keys()) - set(FINAL_REPORT_REQUIRED_FIELDS)
        )
        if unexpected_fields:
            raise ValueError(f"unexpected fields: {', '.join(unexpected_fields)}")

        return cls(
            execution_status=_validate_enum(payload, "execution_status"),
            report_source=_validate_enum(payload, "report_source"),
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
