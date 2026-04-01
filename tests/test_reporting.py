from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from mail_controller.reporting import (
    build_fallback_report,
    build_recovery_report,
    final_or_fallback,
    parse_final_report,
)


@dataclass
class FakeExecution:
    task_name: str
    session_id: str
    cwd: str


@dataclass
class FakeOutcome:
    exit_reason: str


def test_parse_final_report_accepts_valid_json(tmp_path: Path) -> None:
    report_path = tmp_path / "last_message.json"
    report_path.write_text(
        '{"execution_status":"completed","report_source":"codex_final","bootstrap_skill_loaded":true,'
        '"summary":"ok","current_task":"task-a","current_session":"session-a","cwd":"/tmp",'
        '"last_known_action":"done","completed_work":["checked status"],'
        '"modified_files":[],"pending_work":[],"needs_attention":false}'
    )

    report = parse_final_report(report_path)

    assert report.execution_status == "completed"
    assert report.report_source == "codex_final"


def test_build_fallback_report_uses_controller_source() -> None:
    report = build_fallback_report(
        execution_status="interrupted",
        current_task="task-a",
        current_session="session-a",
        cwd="/tmp",
        last_known_action="running tests",
    )

    assert report.report_source == "controller_fallback"


def test_build_recovery_report_marks_reason_and_controller_source() -> None:
    report = build_recovery_report(
        FakeExecution(task_name="task-a", session_id="session-a", cwd="/tmp"),
        reason="process_missing",
    )

    assert report.report_source == "controller_fallback"
    assert report.execution_status == "lost"
    assert report.summary == "controller recovery report (process_missing)"
    assert report.last_known_action == "process_missing"


def test_invalid_resume_report_falls_back_to_checkpoint_and_normalized_status(
    tmp_path: Path,
) -> None:
    report_path = tmp_path / "last_message.json"
    report_path.write_text("not valid json")
    (tmp_path / "checkpoint.md").write_text("phase: tests complete")

    report = final_or_fallback(
        execution=FakeExecution(task_name="task-a", session_id="session-a", cwd="/tmp"),
        outcome=FakeOutcome(exit_reason="force_killed"),
        last_message_path=report_path,
    )

    assert report.report_source == "controller_fallback"
    assert report.execution_status == "interrupted"
    assert "tests complete" in report.last_known_action
