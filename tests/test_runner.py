from __future__ import annotations

from pathlib import Path
import sys
import time
from types import SimpleNamespace

from mail_controller.runner import CodexRunner


def test_runner_builds_codex_argv_with_required_output_flags(tmp_path: Path) -> None:
    runner = CodexRunner(codex_bin="codex", work_root=tmp_path)

    argv = runner.build_run_argv(
        prompt="do work",
        schema_path=tmp_path / "schema.json",
        output_path=tmp_path / "report.json",
    )

    assert "--json" in argv
    assert "--output-last-message" in argv
    assert "--output-schema" in argv


def test_runner_extracts_codex_thread_id_from_start_output(tmp_path: Path) -> None:
    runner = CodexRunner(codex_bin="python", work_root=tmp_path)

    result = runner.parse_start_result('{"thread_id":"thread-123"}')

    assert result.codex_thread_id == "thread-123"


def test_resume_uses_output_last_message_without_output_schema(tmp_path: Path) -> None:
    runner = CodexRunner(codex_bin="codex", work_root=tmp_path)

    argv = runner.build_resume_argv(
        session_id="thread-123",
        prompt="continue",
        output_path=tmp_path / "report.json",
    )

    assert "--output-last-message" in argv
    assert "--output-schema" not in argv


def test_interrupt_escalates_to_force_kill_when_child_ignores_sigint(
    tmp_path: Path,
) -> None:
    runner = CodexRunner(codex_bin=sys.executable, work_root=tmp_path)
    script = Path(__file__).with_name("scripts") / "long_running_child.py"

    handle = runner.start_fake_long_running([str(script)])
    outcome = runner.interrupt(handle, grace_seconds=0.1, hard_stop_seconds=0.1)

    assert outcome.exit_reason == "force_killed"


def test_interrupt_accepts_execution_refs_without_process_handle(tmp_path: Path) -> None:
    runner = CodexRunner(codex_bin=sys.executable, work_root=tmp_path)
    script = Path(__file__).with_name("scripts") / "long_running_child.py"

    handle = runner.start_fake_long_running([str(script)])
    execution = SimpleNamespace(
        pid=handle.pid,
        process_group_id=handle.process_group_id,
    )

    outcome = runner.interrupt(execution, grace_seconds=0.1, hard_stop_seconds=0.1)

    assert outcome.exit_reason == "force_killed"


def test_poll_marks_zero_exit_children_completed(tmp_path: Path) -> None:
    runner = CodexRunner(codex_bin=sys.executable, work_root=tmp_path)
    handle = runner._spawn([sys.executable, "-c", "raise SystemExit(0)"], cwd=tmp_path)
    time.sleep(0.05)
    execution = SimpleNamespace(pid=handle.pid, process_group_id=handle.process_group_id)

    outcome = runner.poll(execution)

    assert outcome == {"exit_reason": "completed", "state": "ended"}


def test_poll_marks_nonzero_exit_children_failed(tmp_path: Path) -> None:
    runner = CodexRunner(codex_bin=sys.executable, work_root=tmp_path)
    handle = runner._spawn([sys.executable, "-c", "raise SystemExit(3)"], cwd=tmp_path)
    time.sleep(0.05)
    execution = SimpleNamespace(pid=handle.pid, process_group_id=handle.process_group_id)

    outcome = runner.poll(execution)

    assert outcome == {"exit_reason": "failed", "state": "ended"}


def test_poll_leaves_starting_execution_without_pid_pending(tmp_path: Path) -> None:
    runner = CodexRunner(codex_bin="codex", work_root=tmp_path)
    execution = SimpleNamespace(state="starting", pid=None, process_group_id=None)

    outcome = runner.poll(execution)

    assert outcome is None


def test_interrupt_returns_lost_without_process_group_identity(tmp_path: Path) -> None:
    runner = CodexRunner(codex_bin="codex", work_root=tmp_path)
    execution = SimpleNamespace(pid=None, process_group_id=None)

    outcome = runner.interrupt(execution, grace_seconds=0.1, hard_stop_seconds=0.1)

    assert outcome.exit_reason == "lost"


def test_interrupt_returns_lost_for_nonpositive_process_group_identity(tmp_path: Path) -> None:
    runner = CodexRunner(codex_bin="codex", work_root=tmp_path)
    execution = SimpleNamespace(pid=123, process_group_id=0)

    outcome = runner.interrupt(execution, grace_seconds=0.1, hard_stop_seconds=0.1)

    assert outcome.exit_reason == "lost"
