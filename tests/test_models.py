from __future__ import annotations

import json
from pathlib import Path

import pytest

from mail_controller.models import FinalReport


def _payload() -> dict:
    return {
        "execution_status": "completed",
        "report_source": "codex_final",
        "bootstrap_skill_loaded": True,
        "summary": "done",
        "current_task": "Task 2",
        "current_session": "abc123",
        "cwd": "/tmp/project",
        "last_known_action": "implemented files",
        "artifacts_or_changes": ["file1", "file2"],
        "next_recommended_action": ["run tests"],
        "needs_attention": False,
    }


def test_final_report_from_dict_requires_bootstrap_skill_loaded() -> None:
    payload = _payload()
    payload.pop("bootstrap_skill_loaded")

    with pytest.raises(ValueError, match="bootstrap_skill_loaded is required"):
        FinalReport.from_dict(payload)


def test_final_report_from_dict_requires_other_required_fields() -> None:
    payload = _payload()
    payload.pop("summary")

    with pytest.raises(ValueError, match="summary"):
        FinalReport.from_dict(payload)


def test_final_report_from_dict_creates_dataclass() -> None:
    payload = _payload()

    report = FinalReport.from_dict(payload)

    assert report == FinalReport(
        execution_status="completed",
        report_source="codex_final",
        bootstrap_skill_loaded=True,
        summary="done",
        current_task="Task 2",
        current_session="abc123",
        cwd="/tmp/project",
        last_known_action="implemented files",
        artifacts_or_changes=("file1", "file2"),
        next_recommended_action=("run tests",),
        needs_attention=False,
    )
    assert isinstance(report.artifacts_or_changes, tuple)
    assert isinstance(report.next_recommended_action, tuple)


@pytest.mark.parametrize(
    ("field_name", "value"),
    [
        ("summary", 123),
        ("current_task", 123),
        ("current_session", 123),
        ("cwd", 123),
        ("last_known_action", 123),
        ("bootstrap_skill_loaded", "yes"),
        ("needs_attention", "no"),
    ],
)
def test_final_report_from_dict_rejects_wrong_scalar_types(
    field_name: str,
    value: object,
) -> None:
    payload = _payload()
    payload[field_name] = value

    with pytest.raises(ValueError, match=field_name):
        FinalReport.from_dict(payload)


@pytest.mark.parametrize(
    ("field_name", "value"),
    [
        ("execution_status", "unknown"),
        ("report_source", "other"),
    ],
)
def test_final_report_from_dict_rejects_invalid_enum_values(
    field_name: str,
    value: str,
) -> None:
    payload = _payload()
    payload[field_name] = value

    with pytest.raises(ValueError, match=field_name):
        FinalReport.from_dict(payload)


@pytest.mark.parametrize(
    ("field_name", "value"),
    [
        ("artifacts_or_changes", "not-a-list"),
        ("artifacts_or_changes", ("tuple", "is", "not", "allowed")),
        ("next_recommended_action", "not-a-list"),
        ("next_recommended_action", ("tuple", "is", "not", "allowed")),
    ],
)
def test_final_report_from_dict_rejects_non_list_array_fields(
    field_name: str,
    value: object,
) -> None:
    payload = _payload()
    payload[field_name] = value

    with pytest.raises(ValueError, match=field_name):
        FinalReport.from_dict(payload)


@pytest.mark.parametrize(
    ("field_name", "value"),
    [
        ("artifacts_or_changes", ["ok", 123]),
        ("next_recommended_action", ["ok", 123]),
    ],
)
def test_final_report_from_dict_rejects_non_string_array_items(
    field_name: str,
    value: list[object],
) -> None:
    payload = _payload()
    payload[field_name] = value

    with pytest.raises(ValueError, match=field_name):
        FinalReport.from_dict(payload)


def test_final_report_from_dict_rejects_additional_properties() -> None:
    payload = _payload()
    payload["extra"] = "not allowed"

    with pytest.raises(ValueError, match="unexpected fields"):
        FinalReport.from_dict(payload)


def test_final_report_from_dict_copies_array_inputs() -> None:
    payload = _payload()
    report = FinalReport.from_dict(payload)
    payload["artifacts_or_changes"].append("later-change")
    payload["next_recommended_action"].append("later-change")

    assert report.artifacts_or_changes == ("file1", "file2")
    assert report.next_recommended_action == ("run tests",)


def test_final_report_schema_required_fields_and_enums() -> None:
    schema_path = (
        Path(__file__).resolve().parents[1] / "schemas" / "final_report.schema.json"
    )
    schema = json.loads(schema_path.read_text(encoding="utf-8"))

    expected_required = [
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
    ]

    assert set(schema["required"]) == set(expected_required)
    assert len(schema["required"]) == len(expected_required)
    assert schema["additionalProperties"] is False
    assert schema["properties"]["report_source"]["enum"] == [
        "codex_final",
        "controller_fallback",
    ]
    assert schema["properties"]["execution_status"]["enum"] == [
        "completed",
        "interrupted",
        "failed",
        "timed_out",
        "lost",
        "blocked",
    ]
    assert schema["properties"]["artifacts_or_changes"] == {
        "type": "array",
        "items": {"type": "string"},
    }
    assert schema["properties"]["next_recommended_action"] == {
        "type": "array",
        "items": {"type": "string"},
    }
