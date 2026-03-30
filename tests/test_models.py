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


def test_final_report_from_dict_creates_dataclass() -> None:
    payload = _payload()

    report = FinalReport.from_dict(payload)

    assert report == FinalReport(**payload)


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

    assert schema["required"] == expected_required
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
