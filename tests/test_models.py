from __future__ import annotations

from dataclasses import fields
import json
from pathlib import Path

import pytest

from mail_controller.models import (
    FINAL_REPORT_ARRAY_FIELDS,
    FINAL_REPORT_BOOLEAN_FIELDS,
    FINAL_REPORT_ENUMS,
    FINAL_REPORT_REQUIRED_FIELDS,
    FINAL_REPORT_STRING_FIELDS,
    FinalReport,
)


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
        "completed_work": ["implemented feature", "wrote tests"],
        "modified_files": ["file1", "file2"],
        "pending_work": ["run tests"],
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
        completed_work=["implemented feature", "wrote tests"],
        modified_files=["file1", "file2"],
        pending_work=["run tests"],
        needs_attention=False,
    )
    assert isinstance(report.completed_work, list)
    assert isinstance(report.modified_files, list)
    assert isinstance(report.pending_work, list)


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
        ("completed_work", "not-a-list"),
        ("completed_work", ("tuple", "is", "not", "allowed")),
        ("modified_files", "not-a-list"),
        ("modified_files", ("tuple", "is", "not", "allowed")),
        ("pending_work", "not-a-list"),
        ("pending_work", ("tuple", "is", "not", "allowed")),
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
        ("completed_work", ["ok", 123]),
        ("modified_files", ["ok", 123]),
        ("pending_work", ["ok", 123]),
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
    payload["completed_work"].append("later-change")
    payload["modified_files"].append("later-change")
    payload["pending_work"].append("later-change")

    assert report.completed_work == ["implemented feature", "wrote tests"]
    assert report.modified_files == ["file1", "file2"]
    assert report.pending_work == ["run tests"]


def test_final_report_is_mutable_dataclass() -> None:
    report = FinalReport.from_dict(_payload())

    report.summary = "updated"

    assert report.summary == "updated"


def test_final_report_schema_required_fields_and_enums() -> None:
    schema_path = (
        Path(__file__).resolve().parents[1] / "schemas" / "final_report.schema.json"
    )
    schema = json.loads(schema_path.read_text(encoding="utf-8"))

    assert set(schema["required"]) == set(FINAL_REPORT_REQUIRED_FIELDS)
    assert len(schema["required"]) == len(FINAL_REPORT_REQUIRED_FIELDS)
    assert {field.name for field in fields(FinalReport)} == set(
        FINAL_REPORT_REQUIRED_FIELDS
    )
    assert set(schema["properties"]) == set(FINAL_REPORT_REQUIRED_FIELDS)
    assert len(schema["properties"]) == len(FINAL_REPORT_REQUIRED_FIELDS)
    assert schema["additionalProperties"] is False
    for field_name, allowed_values in FINAL_REPORT_ENUMS.items():
        assert schema["properties"][field_name]["enum"] == list(allowed_values)
        assert schema["properties"][field_name]["type"] == "string"
    for field_name in FINAL_REPORT_STRING_FIELDS:
        assert schema["properties"][field_name]["type"] == "string"
    for field_name in FINAL_REPORT_BOOLEAN_FIELDS:
        assert schema["properties"][field_name]["type"] == "boolean"
    for field_name in FINAL_REPORT_ARRAY_FIELDS:
        assert schema["properties"][field_name] == {
            "type": "array",
            "items": {"type": "string"},
        }
