import json
from pathlib import Path

import pytest

from mail_controller.context import write_execution_context


def test_write_execution_context_materializes_expected_files(tmp_path: Path):
    paths = write_execution_context(
        tmp_path,
        {
            "command": "run",
            "task": "mail-controller",
            "session": "session-a",
            "cwd": "/tmp/mail-controller",
            "mode": "controller-driven",
            "risk_flags": ["remote"],
            "report_schema_path": "/tmp/schema.json",
        },
    )
    assert paths.execution_context_path.exists()
    assert paths.checkpoint_path.exists()
    payload = json.loads(paths.execution_context_path.read_text())
    assert {
        "command",
        "task",
        "session",
        "cwd",
        "mode",
        "risk_flags",
        "report_schema_path",
    } <= set(payload)


def test_write_execution_context_resets_checkpoint_on_repeated_writes(tmp_path: Path):
    paths = write_execution_context(
        tmp_path,
        {
            "command": "run",
            "task": "mail-controller",
            "session": "session-a",
            "cwd": "/tmp/mail-controller",
            "mode": "controller-driven",
            "risk_flags": ["remote"],
            "report_schema_path": "/tmp/schema.json",
        },
    )

    paths.checkpoint_path.write_text("phase: previous run\n")

    write_execution_context(
        tmp_path,
        {
            "command": "resume",
            "task": "mail-controller",
            "session": "session-a",
            "cwd": "/tmp/mail-controller",
            "mode": "controller-driven",
            "risk_flags": ["remote", "mail"],
            "report_schema_path": "/tmp/schema.json",
        },
    )

    assert paths.checkpoint_path.read_text() == "# Checkpoint\n"


def test_write_execution_context_rejects_invalid_payloads(tmp_path: Path):
    with pytest.raises(ValueError, match="task is required"):
        write_execution_context(
            tmp_path,
            {
                "command": "run",
                "session": "session-a",
                "cwd": "/tmp/mail-controller",
                "mode": "controller-driven",
                "risk_flags": ["remote"],
                "report_schema_path": "/tmp/schema.json",
            },
        )

    with pytest.raises(ValueError, match="risk_flags must be a list of strings"):
        write_execution_context(
            tmp_path,
            {
                "command": "run",
                "task": "mail-controller",
                "session": "session-a",
                "cwd": "/tmp/mail-controller",
                "mode": "controller-driven",
                "risk_flags": "remote",
                "report_schema_path": "/tmp/schema.json",
            },
        )

    with pytest.raises(ValueError, match="unexpected fields: extra"):
        write_execution_context(
            tmp_path,
            {
                "command": "run",
                "task": "mail-controller",
                "session": "session-a",
                "cwd": "/tmp/mail-controller",
                "mode": "controller-driven",
                "risk_flags": ["remote"],
                "report_schema_path": "/tmp/schema.json",
                "extra": "nope",
            },
        )


def test_write_execution_context_writes_custom_task_context(tmp_path: Path):
    paths = write_execution_context(
        tmp_path,
        {
            "command": "run",
            "task": "mail-controller",
            "session": "session-a",
            "cwd": "/tmp/mail-controller",
            "mode": "controller-driven",
            "risk_flags": ["remote"],
            "report_schema_path": "/tmp/schema.json",
        },
        task_context_text="# Task Context\n\nUse the attached mail thread.\n",
    )

    assert (
        paths.task_context_path.read_text()
        == "# Task Context\n\nUse the attached mail thread.\n"
    )


def test_write_execution_context_does_not_clobber_existing_task_context_when_omitted(
    tmp_path: Path,
):
    paths = write_execution_context(
        tmp_path,
        {
            "command": "run",
            "task": "mail-controller",
            "session": "session-a",
            "cwd": "/tmp/mail-controller",
            "mode": "controller-driven",
            "risk_flags": ["remote"],
            "report_schema_path": "/tmp/schema.json",
        },
        task_context_text="# Task Context\n\nOriginal context.\n",
    )

    write_execution_context(
        tmp_path,
        {
            "command": "resume",
            "task": "mail-controller",
            "session": "session-a",
            "cwd": "/tmp/mail-controller",
            "mode": "controller-driven",
            "risk_flags": ["remote"],
            "report_schema_path": "/tmp/schema.json",
        },
    )

    assert paths.task_context_path.read_text() == "# Task Context\n\nOriginal context.\n"
