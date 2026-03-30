from pathlib import Path

from mail_controller.store import Store


def test_record_command_is_idempotent_by_sender_and_request_id(tmp_path: Path):
    store = Store(tmp_path / "state.db")
    store.initialize()
    first = store.record_command("mail", "ops@example.com", "req-1", "msg-1", {"cmd": "status"})
    second = store.record_command("mail", "ops@example.com", "req-1", "msg-2", {"cmd": "status"})
    assert first.command_id == second.command_id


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
    store.set_lock_state(active_execution_id="exec-1", lock_state="handoff")
    store.clear_lock()
    assert store.get_runtime_lock().lock_state == "idle"

