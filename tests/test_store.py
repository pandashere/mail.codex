from pathlib import Path

import datetime
import pytest
import sqlite3

from mail_controller.store import Store


def test_record_command_is_idempotent_by_sender_and_request_id(tmp_path: Path):
    store = Store(tmp_path / "state.db")
    store.initialize()
    first = store.record_command("mail", "ops@example.com", "req-1", "msg-1", {"cmd": "status"})
    second = store.record_command("mail", "ops@example.com", "req-1", "msg-2", {"cmd": "status"})
    assert first.command_id == second.command_id


def test_create_task_if_missing_does_not_overwrite_existing_cwd(tmp_path: Path):
    store = Store(tmp_path / "state.db")
    store.initialize()

    first, created_first = store.create_task_if_missing("task-a", "/tmp/first")
    second, created_second = store.create_task_if_missing("task-a", "/tmp/second")

    assert created_first is True
    assert created_second is False
    assert first.task_id == second.task_id
    assert second.cwd == "/tmp/first"


def test_store_tracks_current_task_latest_session_and_archived_sessions(tmp_path: Path):
    store = Store(tmp_path / "state.db")
    store.initialize()
    store.create_task("task-a", "/tmp/task-a")
    store.set_current_task("task-a")
    store.create_session("session-a", "task-a", "/tmp/task-a")
    store.archive_session("session-a")
    assert store.get_current_task().name == "task-a"
    assert store.get_latest_session_for_task("task-a", include_archived=True).session_id == "session-a"


def test_force_handoff_does_not_leave_phantom_lock(tmp_path: Path):
    store = Store(tmp_path / "state.db")
    store.initialize()
    store.create_task("task-a", "/tmp/task-a")
    session = store.create_session("session-a", "task-a", "/tmp/task-a")
    command = store.record_command("mail", "ops@example.com", "req-handoff", "msg-handoff", {"cmd": "run"})
    execution = store.create_execution(command.command_id, session.session_id)
    store.set_lock_state(active_execution_id=execution.execution_id, lock_state="handoff")
    store.clear_lock()
    assert store.get_runtime_lock().lock_state == "idle"


def test_set_lock_state_clears_stale_ids_when_execution_is_cleared(tmp_path: Path):
    store = Store(tmp_path / "state.db")
    store.initialize()
    store.create_task("task-a", "/tmp/task-a")
    session = store.create_session("session-a", "task-a", "/tmp/task-a")
    command = store.record_command("mail", "ops@example.com", "req-lock-1", "msg-lock-1", {"cmd": "run"})
    execution = store.create_execution(command.command_id, session.session_id)

    store.transfer_lock_to(execution.execution_id, lock_state="running")
    store.set_lock_state(active_execution_id=None, lock_state="handoff")

    lock = store.get_runtime_lock()
    assert lock.active_execution_id is None
    assert lock.active_command_id is None
    assert lock.active_session_id is None
    assert lock.active_task_id is None
    assert lock.lock_state == "handoff"


def test_set_lock_state_raises_for_unknown_replacement_execution(tmp_path: Path):
    store = Store(tmp_path / "state.db")
    store.initialize()
    store.create_task("task-a", "/tmp/task-a")
    session = store.create_session("session-a", "task-a", "/tmp/task-a")
    command = store.record_command("mail", "ops@example.com", "req-lock-2", "msg-lock-2", {"cmd": "run"})
    execution = store.create_execution(command.command_id, session.session_id)

    store.transfer_lock_to(execution.execution_id, lock_state="running")
    with pytest.raises(ValueError, match="unknown execution"):
        store.set_lock_state(active_execution_id="exec-missing", lock_state="lost")

    lock = store.get_runtime_lock()
    assert lock.active_execution_id == execution.execution_id
    assert lock.active_command_id == command.command_id
    assert lock.active_session_id == session.session_id
    assert lock.active_task_id == session.task_id
    assert lock.lock_state == "running"


def test_set_lock_state_idle_clears_all_active_ids_regardless_of_passed_values(
    tmp_path: Path,
):
    store = Store(tmp_path / "state.db")
    store.initialize()
    store.create_task("task-a", "/tmp/task-a")
    session = store.create_session("session-a", "task-a", "/tmp/task-a")
    command = store.record_command("mail", "ops@example.com", "req-idle", "msg-idle", {"cmd": "run"})
    execution = store.create_execution(command.command_id, session.session_id)
    store.transfer_lock_to(execution.execution_id, lock_state="running")

    store.set_lock_state(
        active_task_id="task-missing",
        active_session_id="session-missing",
        active_command_id="command-missing",
        active_execution_id="exec-missing",
        lock_state="idle",
    )

    lock = store.get_runtime_lock()
    assert lock.lock_state == "idle"
    assert lock.active_task_id is None
    assert lock.active_session_id is None
    assert lock.active_command_id is None
    assert lock.active_execution_id is None


def test_set_lock_state_running_requires_active_execution_id(tmp_path: Path):
    store = Store(tmp_path / "state.db")
    store.initialize()
    store.create_task("task-a", "/tmp/task-a")
    session = store.create_session("session-a", "task-a", "/tmp/task-a")
    command = store.record_command("mail", "ops@example.com", "req-running", "msg-running", {"cmd": "run"})

    with pytest.raises(ValueError, match="running lock state requires active_execution_id"):
        store.set_lock_state(
            active_task_id=session.task_id,
            active_session_id=session.session_id,
            active_command_id=command.command_id,
            lock_state="running",
        )

    assert store.get_runtime_lock().lock_state == "idle"


def test_get_latest_session_for_task_agrees_with_mark_session_current(tmp_path: Path):
    store = Store(tmp_path / "state.db")
    store.initialize()

    # Force distinct "updated_at" timestamps so a buggy implementation that orders only
    # by updated_at will prefer session-b even after marking session-a current.
    times = iter(
        [
            "2026-01-01T00:00:00+00:00",
            "2026-01-01T00:00:01+00:00",
            "2026-01-01T00:00:02+00:00",
            "2026-01-01T00:00:03+00:00",
        ]
    )
    store._now = lambda: next(times)  # type: ignore[method-assign]

    store.create_task("task-a", "/tmp/task-a")
    store.create_session("session-a", "task-a", "/tmp/task-a")
    store.create_session("session-b", "task-a", "/tmp/task-a")

    assert store.get_latest_session_for_task("task-a").session_id == "session-b"
    store.mark_session_current("session-a")
    assert store.get_latest_session_for_task("task-a").session_id == "session-a"


def test_create_archived_session_does_not_clobber_explicit_current_session(tmp_path: Path):
    store = Store(tmp_path / "state.db")
    store.initialize()
    store.create_task("task-a", "/tmp/task-a")
    store.create_session("session-a", "task-a", "/tmp/task-a")
    store.mark_session_current("session-a")

    store.create_session("session-b", "task-a", "/tmp/task-a", archived=True)

    task = store.get_task("task-a")
    assert task.latest_session_id == "session-a"
    assert store.get_latest_session_for_task("task-a").session_id == "session-a"
    assert store.get_latest_session_for_task("task-a", include_archived=True).session_id == "session-a"


def test_get_latest_session_for_task_ignores_archived_stale_latest_pointer_by_default(
    tmp_path: Path,
):
    store = Store(tmp_path / "state.db")
    store.initialize()
    store.create_task("task-a", "/tmp/task-a")
    store.create_session("session-a", "task-a", "/tmp/task-a")
    store.create_session("session-b", "task-a", "/tmp/task-a")

    store.archive_session("session-b")

    assert store.get_latest_session_for_task("task-a").session_id == "session-a"
    assert store.get_latest_session_for_task("task-a", include_archived=True).session_id == "session-b"


def test_latest_execution_report_is_stable_for_back_to_back_executions_in_same_second(
    tmp_path: Path,
):
    store = Store(tmp_path / "state.db")
    store.initialize()

    # Ensure started_at ties so ordering can't depend on second-resolution timestamps.
    store._now = lambda: "2026-01-01T00:00:00+00:00"  # type: ignore[method-assign]

    store.create_task("task-a", "/tmp/task-a")
    session = store.create_session("session-a", "task-a", "/tmp/task-a")

    cmd1 = store.record_command("mail", "ops@example.com", "req-10", "msg-10", {"cmd": "run"})
    exec1 = store.create_execution(cmd1.command_id, session.session_id)
    store.attach_report(exec1.execution_id, {"report_source": "controller_fallback", "summary": "first"})

    cmd2 = store.record_command("mail", "ops@example.com", "req-11", "msg-11", {"cmd": "run"})
    exec2 = store.create_execution(cmd2.command_id, session.session_id)
    store.attach_report(exec2.execution_id, {"report_source": "controller_fallback", "summary": "second"})

    assert store.latest_execution_report()["summary"] == "second"


def test_latest_execution_report_orders_by_report_attachment_time_not_execution_row(
    tmp_path: Path,
):
    store = Store(tmp_path / "state.db")
    store.initialize()

    # We want: execution-2 is created later, but execution-1 gets a report attached later.
    # latest_execution_report() must return the newest *attached report*.
    times = iter(
        [
            # setup: task/session/commands/executions
            "2026-01-01T00:00:00+00:00",
            "2026-01-01T00:00:00+00:00",
            "2026-01-01T00:00:00+00:00",
            "2026-01-01T00:00:00+00:00",
            "2026-01-01T00:00:00+00:00",
            "2026-01-01T00:00:00+00:00",
            # attach report to exec-2 first
            "2026-01-01T00:00:01+00:00",
            # attach report to exec-1 later
            "2026-01-01T00:00:02+00:00",
        ]
    )
    store._now = lambda: next(times)  # type: ignore[method-assign]

    store.create_task("task-a", "/tmp/task-a")
    session = store.create_session("session-a", "task-a", "/tmp/task-a")

    cmd1 = store.record_command("mail", "ops@example.com", "req-20", "msg-20", {"cmd": "run"})
    exec1 = store.create_execution(cmd1.command_id, session.session_id)

    cmd2 = store.record_command("mail", "ops@example.com", "req-21", "msg-21", {"cmd": "run"})
    exec2 = store.create_execution(cmd2.command_id, session.session_id)

    store.attach_report(exec2.execution_id, {"report_source": "controller_fallback", "summary": "exec2-report"})
    store.attach_report(exec1.execution_id, {"report_source": "controller_fallback", "summary": "exec1-report"})

    assert store.latest_execution_report()["summary"] == "exec1-report"


def test_latest_execution_report_breaks_ties_by_monotonic_attachment_order(tmp_path: Path):
    store = Store(tmp_path / "state.db")
    store.initialize()

    # Force equal timestamps for report attachments so timestamp ordering cannot help.
    store._now = lambda: "2026-01-01T00:00:00+00:00"  # type: ignore[method-assign]

    store.create_task("task-a", "/tmp/task-a")
    session = store.create_session("session-a", "task-a", "/tmp/task-a")

    cmd1 = store.record_command("mail", "ops@example.com", "req-30", "msg-30", {"cmd": "run"})
    exec1 = store.create_execution(cmd1.command_id, session.session_id)

    cmd2 = store.record_command("mail", "ops@example.com", "req-31", "msg-31", {"cmd": "run"})
    exec2 = store.create_execution(cmd2.command_id, session.session_id)

    # exec1 was created first, but we attach its report last (same timestamp).
    store.attach_report(exec2.execution_id, {"report_source": "controller_fallback", "summary": "first-attach"})
    store.attach_report(exec1.execution_id, {"report_source": "controller_fallback", "summary": "second-attach"})

    assert store.latest_execution_report()["summary"] == "second-attach"


def test_initialize_migrates_missing_legacy_reports_when_report_table_is_partial(
    tmp_path: Path,
):
    store = Store(tmp_path / "state.db")
    store.initialize()
    store.create_task("task-a", "/tmp/task-a")
    session = store.create_session("session-a", "task-a", "/tmp/task-a")

    cmd1 = store.record_command("mail", "ops@example.com", "req-legacy-1", "msg-legacy-1", {"cmd": "run"})
    exec1 = store.create_execution(cmd1.command_id, session.session_id)
    store.attach_report(exec1.execution_id, {"report_source": "controller_fallback", "summary": "new-report"})

    cmd2 = store.record_command("mail", "ops@example.com", "req-legacy-2", "msg-legacy-2", {"cmd": "run"})
    exec2 = store.create_execution(cmd2.command_id, session.session_id)
    legacy_report = {"report_source": "controller_fallback", "summary": "legacy-report"}
    legacy_attached_at = "2026-01-01T00:00:00+00:00"

    with store._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            "UPDATE executions SET report_status = ?, report_payload_json = ?, report_attached_at = ?, last_event_at = ? "
            "WHERE execution_id = ?",
            (
                "completed",
                store._json(legacy_report),
                legacy_attached_at,
                legacy_attached_at,
                exec2.execution_id,
            ),
        )

    store.initialize()
    store.initialize()

    reports = store.execution_reports_for(exec2.execution_id)
    assert len(reports) == 1
    assert reports[0]["summary"] == "legacy-report"


def test_latest_execution_report_prefers_newest_report_after_legacy_backfill(
    tmp_path: Path,
):
    store = Store(tmp_path / "state.db")
    store.initialize()
    store.create_task("task-a", "/tmp/task-a")
    session = store.create_session("session-a", "task-a", "/tmp/task-a")

    times = iter(
        [
            "2026-01-01T00:00:00+00:00",
            "2026-01-01T00:00:00+00:00",
            "2026-01-01T00:00:05+00:00",
            "2026-01-01T00:00:06+00:00",
            "2026-01-01T00:00:07+00:00",
            "2026-01-01T00:00:08+00:00",
        ]
    )
    store._now = lambda: next(times)  # type: ignore[method-assign]

    cmd1 = store.record_command("mail", "ops@example.com", "req-newest", "msg-newest", {"cmd": "run"})
    exec1 = store.create_execution(cmd1.command_id, session.session_id)
    store.attach_report(exec1.execution_id, {"report_source": "controller_fallback", "summary": "newest"})

    cmd2 = store.record_command("mail", "ops@example.com", "req-older", "msg-older", {"cmd": "run"})
    exec2 = store.create_execution(cmd2.command_id, session.session_id)

    with store._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            "UPDATE executions SET report_status = ?, report_payload_json = ?, report_attached_at = ?, last_event_at = ? "
            "WHERE execution_id = ?",
            (
                "completed",
                store._json({"report_source": "controller_fallback", "summary": "older-legacy"}),
                "2026-01-01T00:00:01+00:00",
                "2026-01-01T00:00:01+00:00",
                exec2.execution_id,
            ),
        )

    store.initialize()

    assert store.latest_execution_report()["summary"] == "newest"


def test_latest_execution_report_prefers_existing_live_report_on_attached_at_tie_after_backfill(
    tmp_path: Path,
):
    store = Store(tmp_path / "state.db")
    store.initialize()
    store.create_task("task-a", "/tmp/task-a")
    session = store.create_session("session-a", "task-a", "/tmp/task-a")

    store._now = lambda: "2026-01-01T00:00:05+00:00"  # type: ignore[method-assign]

    cmd1 = store.record_command("mail", "ops@example.com", "req-live", "msg-live", {"cmd": "run"})
    exec1 = store.create_execution(cmd1.command_id, session.session_id)
    store.attach_report(exec1.execution_id, {"report_source": "controller_fallback", "summary": "live-report"})

    cmd2 = store.record_command("mail", "ops@example.com", "req-legacy-tie", "msg-legacy-tie", {"cmd": "run"})
    exec2 = store.create_execution(cmd2.command_id, session.session_id)

    with store._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            "UPDATE executions SET report_status = ?, report_payload_json = ?, report_attached_at = ?, last_event_at = ? "
            "WHERE execution_id = ?",
            (
                "completed",
                store._json({"report_source": "controller_fallback", "summary": "legacy-tie"}),
                "2026-01-01T00:00:05+00:00",
                "2026-01-01T00:00:05+00:00",
                exec2.execution_id,
            ),
        )

    store.initialize()

    assert store.latest_execution_report()["summary"] == "live-report"


def test_latest_execution_report_prefers_later_attachment_on_same_timestamp_tie(
    tmp_path: Path,
):
    store = Store(tmp_path / "state.db")
    store.initialize()
    store.create_task("task-a", "/tmp/task-a")
    session = store.create_session("session-a", "task-a", "/tmp/task-a")

    times = iter(
        [
            "2026-01-01T00:00:00+00:00",  # cmd1
            "2026-01-01T00:00:01+00:00",  # exec1 started_at
            "2026-01-01T00:00:02+00:00",  # cmd2
            "2026-01-01T00:00:03+00:00",  # exec2 started_at
            "2026-01-01T00:00:05+00:00",  # exec2 report attaches first
            "2026-01-01T00:00:05+00:00",  # exec1 report attaches second, same timestamp
        ]
    )
    store._now = lambda: next(times)  # type: ignore[method-assign]

    cmd1 = store.record_command("mail", "ops@example.com", "req-tie-1", "msg-tie-1", {"cmd": "run"})
    exec1 = store.create_execution(cmd1.command_id, session.session_id)

    cmd2 = store.record_command("mail", "ops@example.com", "req-tie-2", "msg-tie-2", {"cmd": "run"})
    exec2 = store.create_execution(cmd2.command_id, session.session_id)

    store.attach_report(exec2.execution_id, {"report_source": "controller_fallback", "summary": "first-attached"})
    store.attach_report(exec1.execution_id, {"report_source": "controller_fallback", "summary": "second-attached"})

    assert store.latest_execution_report()["summary"] == "second-attached"


def test_initialize_normalizes_pre_source_priority_rows_for_tie_breaking(tmp_path: Path):
    db_path = tmp_path / "legacy-reports.db"
    with sqlite3.connect(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE tasks (
                task_id TEXT PRIMARY KEY,
                name TEXT NOT NULL UNIQUE,
                cwd TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                latest_session_id TEXT,
                archived INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE sessions (
                session_id TEXT PRIMARY KEY,
                task_id TEXT NOT NULL REFERENCES tasks(task_id),
                codex_thread_id TEXT,
                cwd TEXT NOT NULL,
                status TEXT NOT NULL,
                summary TEXT NOT NULL DEFAULT '',
                archived INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE commands (
                command_id TEXT PRIMARY KEY,
                source_type TEXT NOT NULL,
                source_sender TEXT NOT NULL,
                request_id TEXT NOT NULL,
                source_message_id TEXT NOT NULL,
                parsed_command_json TEXT NOT NULL,
                status TEXT NOT NULL,
                decision_reason TEXT NOT NULL DEFAULT '',
                result_summary_json TEXT,
                created_at TEXT NOT NULL,
                finished_at TEXT,
                UNIQUE (source_sender, request_id)
            );

            CREATE TABLE executions (
                execution_id TEXT PRIMARY KEY,
                command_id TEXT NOT NULL REFERENCES commands(command_id),
                session_id TEXT NOT NULL REFERENCES sessions(session_id),
                pid INTEGER,
                process_group_id INTEGER,
                last_message_path TEXT,
                state TEXT NOT NULL,
                exit_reason TEXT,
                report_status TEXT,
                report_payload_json TEXT,
                report_attached_at TEXT,
                last_event_at TEXT,
                started_at TEXT NOT NULL,
                ended_at TEXT
            );

            CREATE TABLE execution_reports (
                report_id INTEGER PRIMARY KEY AUTOINCREMENT,
                execution_id TEXT NOT NULL REFERENCES executions(execution_id),
                report_status TEXT,
                report_payload_json TEXT NOT NULL,
                attached_at TEXT NOT NULL
            );
            """
        )
        conn.execute(
            "INSERT INTO tasks (task_id, name, cwd, latest_session_id, archived) VALUES (?, ?, ?, ?, ?)",
            ("task-1", "task-a", "/tmp/task-a", None, 0),
        )
        conn.execute(
            "INSERT INTO sessions (session_id, task_id, codex_thread_id, cwd, status, summary, archived, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "session-1",
                "task-1",
                None,
                "/tmp/task-a",
                "idle",
                "",
                0,
                "2026-01-01T00:00:00+00:00",
                "2026-01-01T00:00:00+00:00",
            ),
        )
        conn.execute(
            "INSERT INTO commands (command_id, source_type, source_sender, request_id, source_message_id, parsed_command_json, status, decision_reason, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("cmd-live", "mail", "ops@example.com", "req-live-old", "msg-live-old", '{"cmd":"run"}', "received", "", "2026-01-01T00:00:00+00:00"),
        )
        conn.execute(
            "INSERT INTO commands (command_id, source_type, source_sender, request_id, source_message_id, parsed_command_json, status, decision_reason, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("cmd-legacy", "mail", "ops@example.com", "req-legacy-old", "msg-legacy-old", '{"cmd":"run"}', "received", "", "2026-01-01T00:00:00+00:00"),
        )
        conn.execute(
            "INSERT INTO executions (execution_id, command_id, session_id, state, report_status, report_payload_json, report_attached_at, last_event_at, started_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "exec-live",
                "cmd-live",
                "session-1",
                "ended",
                "completed",
                '{"report_source":"controller_fallback","summary":"live-report"}',
                "2026-01-01T00:00:05+00:00",
                "2026-01-01T00:00:05+00:00",
                "2026-01-01T00:00:04+00:00",
            ),
        )
        conn.execute(
            "INSERT INTO executions (execution_id, command_id, session_id, state, report_status, report_payload_json, report_attached_at, last_event_at, started_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "exec-legacy",
                "cmd-legacy",
                "session-1",
                "ended",
                "completed",
                '{"report_source":"controller_fallback","summary":"legacy-report"}',
                "2026-01-01T00:00:05+00:00",
                "2026-01-01T00:00:05+00:00",
                "2026-01-01T00:00:01+00:00",
            ),
        )
        # Simulate a pre-source_priority database where a legacy row was inserted after a live row.
        conn.execute(
            "INSERT INTO execution_reports (execution_id, report_status, report_payload_json, attached_at) VALUES (?, ?, ?, ?)",
            ("exec-live", "completed", '{"report_source":"controller_fallback","summary":"live-report"}', "2026-01-01T00:00:05+00:00"),
        )
        conn.execute(
            "INSERT INTO execution_reports (execution_id, report_status, report_payload_json, attached_at) VALUES (?, ?, ?, ?)",
            ("exec-legacy", "completed", '{"report_source":"controller_fallback","summary":"legacy-report"}', "2026-01-01T00:00:05+00:00"),
        )

    store = Store(db_path)
    store.initialize()

    assert store.latest_execution_report()["summary"] == "live-report"


def test_initialize_marks_archived_latest_session_pointer_as_explicit_for_legacy_db(
    tmp_path: Path,
):
    db_path = tmp_path / "legacy.db"
    with sqlite3.connect(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE tasks (
                task_id TEXT PRIMARY KEY,
                name TEXT NOT NULL UNIQUE,
                cwd TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                latest_session_id TEXT,
                archived INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE sessions (
                session_id TEXT PRIMARY KEY,
                task_id TEXT NOT NULL REFERENCES tasks(task_id),
                codex_thread_id TEXT,
                cwd TEXT NOT NULL,
                status TEXT NOT NULL,
                summary TEXT NOT NULL DEFAULT '',
                archived INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        conn.execute(
            "INSERT INTO tasks (task_id, name, cwd, latest_session_id, archived) VALUES (?, ?, ?, ?, ?)",
            ("task-1", "task-a", "/tmp/task-a", "session-archived", 0),
        )
        conn.execute(
            "INSERT INTO sessions (session_id, task_id, codex_thread_id, cwd, status, summary, archived, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "session-archived",
                "task-1",
                None,
                "/tmp/task-a",
                "idle",
                "",
                1,
                "2026-01-01T00:00:00+00:00",
                "2026-01-01T00:00:00+00:00",
            ),
        )

    store = Store(db_path)
    store.initialize()

    task = store.get_task("task-a")
    assert task.latest_session_is_explicit is True
    assert store.get_latest_session_for_task("task-a").session_id == "session-archived"


def test_initialize_repairs_existing_explicit_flag_column_for_archived_latest_pointer(
    tmp_path: Path,
):
    db_path = tmp_path / "legacy-flagged.db"
    with sqlite3.connect(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE tasks (
                task_id TEXT PRIMARY KEY,
                name TEXT NOT NULL UNIQUE,
                cwd TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                latest_session_id TEXT,
                latest_session_is_explicit INTEGER NOT NULL DEFAULT 0,
                archived INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE sessions (
                session_id TEXT PRIMARY KEY,
                task_id TEXT NOT NULL REFERENCES tasks(task_id),
                codex_thread_id TEXT,
                cwd TEXT NOT NULL,
                status TEXT NOT NULL,
                summary TEXT NOT NULL DEFAULT '',
                archived INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        conn.execute(
            "INSERT INTO tasks (task_id, name, cwd, latest_session_id, latest_session_is_explicit, archived) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            ("task-1", "task-a", "/tmp/task-a", "session-archived", 0, 0),
        )
        conn.execute(
            "INSERT INTO sessions (session_id, task_id, codex_thread_id, cwd, status, summary, archived, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "session-archived",
                "task-1",
                None,
                "/tmp/task-a",
                "idle",
                "",
                1,
                "2026-01-01T00:00:00+00:00",
                "2026-01-01T00:00:00+00:00",
            ),
        )

    store = Store(db_path)
    store.initialize()

    task = store.get_task("task-a")
    assert task.latest_session_is_explicit is True
    assert store.get_latest_session_for_task("task-a").session_id == "session-archived"


def test_initialize_repairs_archived_explicit_pointer_even_with_unarchived_sessions(
    tmp_path: Path,
):
    db_path = tmp_path / "legacy-flagged-mixed.db"
    with sqlite3.connect(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE tasks (
                task_id TEXT PRIMARY KEY,
                name TEXT NOT NULL UNIQUE,
                cwd TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                latest_session_id TEXT,
                latest_session_is_explicit INTEGER NOT NULL DEFAULT 0,
                archived INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE sessions (
                session_id TEXT PRIMARY KEY,
                task_id TEXT NOT NULL REFERENCES tasks(task_id),
                codex_thread_id TEXT,
                cwd TEXT NOT NULL,
                status TEXT NOT NULL,
                summary TEXT NOT NULL DEFAULT '',
                archived INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        conn.execute(
            "INSERT INTO tasks (task_id, name, cwd, latest_session_id, latest_session_is_explicit, archived) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            ("task-1", "task-a", "/tmp/task-a", "session-archived", 0, 0),
        )
        conn.execute(
            "INSERT INTO sessions (session_id, task_id, codex_thread_id, cwd, status, summary, archived, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "session-archived",
                "task-1",
                None,
                "/tmp/task-a",
                "idle",
                "",
                1,
                "2026-01-01T00:00:00+00:00",
                "2026-01-01T00:00:00+00:00",
            ),
        )
        conn.execute(
            "INSERT INTO sessions (session_id, task_id, codex_thread_id, cwd, status, summary, archived, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "session-open",
                "task-1",
                None,
                "/tmp/task-a",
                "idle",
                "",
                0,
                "2026-01-01T00:00:01+00:00",
                "2026-01-01T00:00:01+00:00",
            ),
        )

    store = Store(db_path)
    store.initialize()

    task = store.get_task("task-a")
    assert task.latest_session_is_explicit is True
    assert store.get_latest_session_for_task("task-a").session_id == "session-archived"


def test_mark_session_current_makes_archived_session_latest_by_default(tmp_path: Path):
    store = Store(tmp_path / "state.db")
    store.initialize()

    store.create_task("task-a", "/tmp/task-a")
    store.create_session("session-a", "task-a", "/tmp/task-a", archived=True)
    store.create_session("session-b", "task-a", "/tmp/task-a", archived=False)

    # Default latest excludes archived, so it should pick session-b before switching.
    assert store.get_latest_session_for_task("task-a").session_id == "session-b"

    # After explicitly marking current, default latest must return session-a even if archived.
    store.mark_session_current("session-a")
    assert store.get_latest_session_for_task("task-a").session_id == "session-a"


def test_bind_codex_thread_id_raises_for_unknown_session(tmp_path: Path):
    store = Store(tmp_path / "state.db")
    store.initialize()

    with pytest.raises(ValueError, match="unknown session"):
        store.bind_codex_thread_id("session-missing", "thread-123")


def test_mark_command_finished_raises_for_unknown_command(tmp_path: Path):
    store = Store(tmp_path / "state.db")
    store.initialize()

    with pytest.raises(ValueError, match="unknown command"):
        store.mark_command_finished("command-missing", "succeeded", {"status": "ok"})


def test_bind_process_identity_raises_for_unknown_execution(tmp_path: Path):
    store = Store(tmp_path / "state.db")
    store.initialize()

    with pytest.raises(ValueError, match="unknown execution"):
        store.bind_process_identity("execution-missing", 123, 123)


def test_create_execution_raises_for_unknown_command(tmp_path: Path):
    store = Store(tmp_path / "state.db")
    store.initialize()
    store.create_task("task-a", "/tmp/task-a")
    session = store.create_session("session-a", "task-a", "/tmp/task-a")

    with pytest.raises(ValueError, match="unknown command"):
        store.create_execution("command-missing", session.session_id)


def test_create_execution_raises_for_unknown_session(tmp_path: Path):
    store = Store(tmp_path / "state.db")
    store.initialize()
    command = store.record_command("mail", "ops@example.com", "req-create-exec", "msg-create-exec", {"cmd": "run"})

    with pytest.raises(ValueError, match="unknown session"):
        store.create_execution(command.command_id, "session-missing")


def test_initialize_backfills_report_delivery_status_for_existing_reports(tmp_path: Path):
    db_path = tmp_path / "state.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE tasks (
            task_id TEXT PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            cwd TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            latest_session_id TEXT,
            latest_session_is_explicit INTEGER NOT NULL DEFAULT 0,
            archived INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE sessions (
            session_id TEXT PRIMARY KEY,
            task_id TEXT NOT NULL REFERENCES tasks(task_id),
            codex_thread_id TEXT,
            cwd TEXT NOT NULL,
            status TEXT NOT NULL,
            summary TEXT NOT NULL DEFAULT '',
            archived INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE commands (
            command_id TEXT PRIMARY KEY,
            source_type TEXT NOT NULL,
            source_sender TEXT NOT NULL,
            request_id TEXT NOT NULL,
            source_message_id TEXT NOT NULL,
            parsed_command_json TEXT NOT NULL,
            status TEXT NOT NULL,
            decision_reason TEXT NOT NULL DEFAULT '',
            result_summary_json TEXT,
            created_at TEXT NOT NULL,
            finished_at TEXT
        );
        CREATE TABLE executions (
            execution_id TEXT PRIMARY KEY,
            command_id TEXT NOT NULL REFERENCES commands(command_id),
            session_id TEXT NOT NULL REFERENCES sessions(session_id),
            pid INTEGER,
            process_group_id INTEGER,
            last_message_path TEXT,
            state TEXT NOT NULL,
            exit_reason TEXT,
            report_status TEXT,
            report_payload_json TEXT,
            report_attached_at TEXT,
            last_event_at TEXT,
            started_at TEXT NOT NULL,
            ended_at TEXT
        );
        CREATE TABLE execution_reports (
            report_id INTEGER PRIMARY KEY AUTOINCREMENT,
            execution_id TEXT NOT NULL REFERENCES executions(execution_id),
            report_status TEXT,
            report_payload_json TEXT NOT NULL,
            attached_at TEXT NOT NULL,
            source_priority INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE runtime_lock (
            singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
            active_task_id TEXT,
            active_session_id TEXT,
            active_command_id TEXT,
            active_execution_id TEXT,
            lock_state TEXT NOT NULL,
            heartbeat_at TEXT,
            since TEXT NOT NULL
        );
        CREATE TABLE controller_state (
            singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
            current_task_id TEXT
        );
        """
    )
    conn.execute(
        "INSERT INTO tasks (task_id, name, cwd, latest_session_id, latest_session_is_explicit, archived) "
        "VALUES ('task-1', 'task-a', '/tmp/task-a', 'session-1', 1, 0)"
    )
    conn.execute(
        "INSERT INTO sessions (session_id, task_id, codex_thread_id, cwd, status, summary, archived, created_at, updated_at) "
        "VALUES ('session-1', 'task-1', 'thread-1', '/tmp/task-a', 'idle', '', 0, '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')"
    )
    conn.execute(
        "INSERT INTO commands (command_id, source_type, source_sender, request_id, source_message_id, parsed_command_json, status, created_at) "
        "VALUES ('cmd-1', 'mail', 'ops@example.com', 'req-1', 'msg-1', '{\"cmd\":\"run\"}', 'succeeded', '2026-01-01T00:00:00+00:00')"
    )
    conn.execute(
        "INSERT INTO executions (execution_id, command_id, session_id, state, report_status, report_payload_json, report_attached_at, started_at, ended_at) "
        "VALUES ('exec-1', 'cmd-1', 'session-1', 'ended', 'completed', '{\"summary\":\"historic\"}', '2026-01-01T00:00:01+00:00', '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:01+00:00')"
    )
    conn.commit()
    conn.close()

    store = Store(db_path)
    store.initialize()

    execution = store.get_execution("exec-1")
    assert execution.report_delivery_status == "sent"


def test_initialize_leaves_recent_report_delivery_unset(tmp_path: Path):
    db_path = tmp_path / "state.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE tasks (
            task_id TEXT PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            cwd TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            latest_session_id TEXT,
            latest_session_is_explicit INTEGER NOT NULL DEFAULT 0,
            archived INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE sessions (
            session_id TEXT PRIMARY KEY,
            task_id TEXT NOT NULL REFERENCES tasks(task_id),
            codex_thread_id TEXT,
            cwd TEXT NOT NULL,
            status TEXT NOT NULL,
            summary TEXT NOT NULL DEFAULT '',
            archived INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE commands (
            command_id TEXT PRIMARY KEY,
            source_type TEXT NOT NULL,
            source_sender TEXT NOT NULL,
            request_id TEXT NOT NULL,
            source_message_id TEXT NOT NULL,
            parsed_command_json TEXT NOT NULL,
            status TEXT NOT NULL,
            decision_reason TEXT NOT NULL DEFAULT '',
            result_summary_json TEXT,
            created_at TEXT NOT NULL,
            finished_at TEXT
        );
        CREATE TABLE executions (
            execution_id TEXT PRIMARY KEY,
            command_id TEXT NOT NULL REFERENCES commands(command_id),
            session_id TEXT NOT NULL REFERENCES sessions(session_id),
            pid INTEGER,
            process_group_id INTEGER,
            last_message_path TEXT,
            state TEXT NOT NULL,
            exit_reason TEXT,
            report_status TEXT,
            report_payload_json TEXT,
            report_attached_at TEXT,
            last_event_at TEXT,
            started_at TEXT NOT NULL,
            ended_at TEXT
        );
        CREATE TABLE execution_reports (
            report_id INTEGER PRIMARY KEY AUTOINCREMENT,
            execution_id TEXT NOT NULL REFERENCES executions(execution_id),
            report_status TEXT,
            report_payload_json TEXT NOT NULL,
            attached_at TEXT NOT NULL,
            source_priority INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE runtime_lock (
            singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
            active_task_id TEXT,
            active_session_id TEXT,
            active_command_id TEXT,
            active_execution_id TEXT,
            lock_state TEXT NOT NULL,
            heartbeat_at TEXT,
            since TEXT NOT NULL
        );
        CREATE TABLE controller_state (
            singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
            current_task_id TEXT
        );
        """
    )
    now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="microseconds")
    conn.execute(
        "INSERT INTO tasks (task_id, name, cwd, latest_session_id, latest_session_is_explicit, archived) "
        "VALUES ('task-1', 'task-a', '/tmp/task-a', 'session-1', 1, 0)"
    )
    conn.execute(
        "INSERT INTO sessions (session_id, task_id, codex_thread_id, cwd, status, summary, archived, created_at, updated_at) "
        "VALUES ('session-1', 'task-1', 'thread-1', '/tmp/task-a', 'idle', '', 0, ?, ?)",
        (now, now),
    )
    conn.execute(
        "INSERT INTO commands (command_id, source_type, source_sender, request_id, source_message_id, parsed_command_json, status, created_at) "
        "VALUES ('cmd-1', 'mail', 'ops@example.com', 'req-1', 'msg-1', '{\"cmd\":\"run\"}', 'succeeded', ?)",
        (now,),
    )
    conn.execute(
        "INSERT INTO executions (execution_id, command_id, session_id, state, report_status, report_payload_json, report_attached_at, started_at, ended_at) "
        "VALUES ('exec-1', 'cmd-1', 'session-1', 'ended', 'completed', '{\"summary\":\"recent\"}', ?, ?, ?)",
        (now, now, now),
    )
    conn.commit()
    conn.close()

    store = Store(db_path)
    store.initialize()

    execution = store.get_execution("exec-1")
    assert execution.report_delivery_status is None


def test_initialize_marks_legacy_inline_pending_without_target_as_sent(tmp_path: Path):
    db_path = tmp_path / "state.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE tasks (
            task_id TEXT PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            cwd TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            latest_session_id TEXT,
            latest_session_is_explicit INTEGER NOT NULL DEFAULT 0,
            archived INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE sessions (
            session_id TEXT PRIMARY KEY,
            task_id TEXT NOT NULL REFERENCES tasks(task_id),
            codex_thread_id TEXT,
            cwd TEXT NOT NULL,
            status TEXT NOT NULL,
            summary TEXT NOT NULL DEFAULT '',
            archived INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE commands (
            command_id TEXT PRIMARY KEY,
            source_type TEXT NOT NULL,
            source_sender TEXT NOT NULL,
            request_id TEXT NOT NULL,
            source_message_id TEXT NOT NULL,
            parsed_command_json TEXT NOT NULL,
            status TEXT NOT NULL,
            decision_reason TEXT NOT NULL DEFAULT '',
            result_summary_json TEXT,
            created_at TEXT NOT NULL,
            finished_at TEXT
        );
        CREATE TABLE executions (
            execution_id TEXT PRIMARY KEY,
            command_id TEXT NOT NULL REFERENCES commands(command_id),
            session_id TEXT NOT NULL REFERENCES sessions(session_id),
            pid INTEGER,
            process_group_id INTEGER,
            last_message_path TEXT,
            state TEXT NOT NULL,
            exit_reason TEXT,
            report_status TEXT,
            report_payload_json TEXT,
            report_attached_at TEXT,
            report_delivery_status TEXT,
            report_delivery_updated_at TEXT,
            last_event_at TEXT,
            started_at TEXT NOT NULL,
            ended_at TEXT
        );
        CREATE TABLE execution_reports (
            report_id INTEGER PRIMARY KEY AUTOINCREMENT,
            execution_id TEXT NOT NULL REFERENCES executions(execution_id),
            report_status TEXT,
            report_payload_json TEXT NOT NULL,
            attached_at TEXT NOT NULL,
            source_priority INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE runtime_lock (
            singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
            active_task_id TEXT,
            active_session_id TEXT,
            active_command_id TEXT,
            active_execution_id TEXT,
            lock_state TEXT NOT NULL,
            heartbeat_at TEXT,
            since TEXT NOT NULL
        );
        CREATE TABLE controller_state (
            singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
            current_task_id TEXT
        );
        """
    )
    conn.execute(
        "INSERT INTO tasks (task_id, name, cwd, latest_session_id, latest_session_is_explicit, archived) "
        "VALUES ('task-1', 'task-a', '/tmp/task-a', 'session-1', 1, 0)"
    )
    conn.execute(
        "INSERT INTO sessions (session_id, task_id, codex_thread_id, cwd, status, summary, archived, created_at, updated_at) "
        "VALUES ('session-1', 'task-1', 'thread-1', '/tmp/task-a', 'idle', '', 0, '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')"
    )
    conn.execute(
        "INSERT INTO commands (command_id, source_type, source_sender, request_id, source_message_id, parsed_command_json, status, created_at) "
        "VALUES ('cmd-1', 'mail', 'ops@example.com', 'req-1', 'msg-1', '{\"cmd\":\"run\"}', 'failed', '2026-01-01T00:00:00+00:00')"
    )
    conn.execute(
        "INSERT INTO executions (execution_id, command_id, session_id, state, report_status, report_payload_json, "
        "report_attached_at, report_delivery_status, report_delivery_updated_at, started_at, ended_at) "
        "VALUES ('exec-1', 'cmd-1', 'session-1', 'ended', 'interrupted', '{\"summary\":\"legacy-inline\"}', "
        "'2026-01-01T00:00:01+00:00', 'inline_pending', '2026-01-01T00:00:01+00:00', "
        "'2026-01-01T00:00:00+00:00', '2026-01-01T00:00:01+00:00')"
    )
    conn.commit()
    conn.close()

    store = Store(db_path)
    store.initialize()

    execution = store.get_execution("exec-1")
    assert execution.report_delivery_status == "sent"
