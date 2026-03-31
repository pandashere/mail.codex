import json
from pathlib import Path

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

