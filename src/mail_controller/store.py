from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import sqlite3
from typing import Any
from uuid import uuid4
from datetime import datetime, timezone


_UNSET = object()
_REPORT_DELIVERY_STALE_SECONDS = 300.0
_DELIVERY_BACKFILL_HISTORY_SECONDS = 300.0


@dataclass(frozen=True)
class Task:
    task_id: str
    name: str
    cwd: str
    description: str
    latest_session_id: str | None
    latest_session_is_explicit: bool
    archived: bool


@dataclass(frozen=True)
class Session:
    session_id: str
    task_id: str
    codex_thread_id: str | None
    cwd: str
    status: str
    summary: str
    archived: bool
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class Command:
    command_id: str
    source_type: str
    source_sender: str
    request_id: str
    source_message_id: str
    parsed_command: dict[str, Any]
    status: str
    decision_reason: str
    result_summary: dict[str, Any] | None
    created_at: str
    finished_at: str | None


@dataclass(frozen=True)
class Execution:
    execution_id: str
    command_id: str
    session_id: str
    pid: int | None
    process_group_id: int | None
    last_message_path: str | None
    state: str
    exit_reason: str | None
    report_status: str | None
    report_payload: dict[str, Any] | None
    report_attached_at: str | None
    report_delivery_status: str | None
    report_delivery_updated_at: str | None
    report_delivery_to: str | None
    report_delivery_request_id: str | None
    report_delivery_subject: str | None
    last_event_at: str | None
    started_at: str
    ended_at: str | None


@dataclass(frozen=True)
class RuntimeLock:
    active_task_id: str | None
    active_session_id: str | None
    active_command_id: str | None
    active_execution_id: str | None
    lock_state: str
    heartbeat_at: str | None
    since: str


class Store:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self._lock_history: list[str] = []

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        return conn

    def _now(self) -> str:
        # Keep microseconds for diagnostics; ordering should not depend solely on timestamp resolution.
        return datetime.now(timezone.utc).isoformat(timespec="microseconds")

    def _new_id(self) -> str:
        return uuid4().hex

    def _json(self, payload: Any) -> str:
        return json.dumps(payload, sort_keys=True, separators=(",", ":"))

    def _parse_json(self, value: str | None) -> Any:
        if value is None:
            return None
        return json.loads(value)

    def initialize(self) -> None:
        schema_path = Path(__file__).with_name("schema.sql")
        schema = schema_path.read_text(encoding="utf-8")
        with self._connect() as conn:
            conn.executescript(schema)
            task_cols = {
                row["name"] for row in conn.execute("PRAGMA table_info(tasks)").fetchall()
            }
            if "latest_session_is_explicit" not in task_cols:
                conn.execute(
                    "ALTER TABLE tasks ADD COLUMN latest_session_is_explicit INTEGER NOT NULL DEFAULT 0"
                )
            # Repair upgrade paths where archived latest-session pointers existed before
            # the explicit flag, or where a buggy build left the flag at 0.
            conn.execute(
                "UPDATE tasks SET latest_session_is_explicit = 1 "
                "WHERE latest_session_is_explicit = 0 "
                "AND latest_session_id IS NOT NULL "
                "AND EXISTS ("
                "    SELECT 1 FROM sessions "
                "    WHERE sessions.session_id = tasks.latest_session_id "
                "      AND sessions.archived = 1"
                ")"
            )
            # Best-effort forward migration for older DBs: add report_attached_at if missing.
            execution_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(executions)").fetchall()
            }
            if "report_attached_at" not in execution_cols:
                conn.execute("ALTER TABLE executions ADD COLUMN report_attached_at TEXT")
            added_report_delivery_status = "report_delivery_status" not in execution_cols
            added_report_delivery_updated_at = "report_delivery_updated_at" not in execution_cols
            if added_report_delivery_status:
                conn.execute("ALTER TABLE executions ADD COLUMN report_delivery_status TEXT")
            if added_report_delivery_updated_at:
                conn.execute("ALTER TABLE executions ADD COLUMN report_delivery_updated_at TEXT")
            if added_report_delivery_status or added_report_delivery_updated_at:
                cutoff = datetime.now(timezone.utc).timestamp() - _DELIVERY_BACKFILL_HISTORY_SECONDS
                rows = conn.execute(
                    "SELECT execution_id, COALESCE(report_attached_at, last_event_at, started_at) AS delivery_ts "
                    "FROM executions WHERE report_payload_json IS NOT NULL AND report_delivery_status IS NULL"
                ).fetchall()
                for row in rows:
                    try:
                        delivery_ts = datetime.fromisoformat(str(row["delivery_ts"])).timestamp()
                    except (TypeError, ValueError):
                        delivery_ts = 0.0
                    if delivery_ts <= cutoff:
                        conn.execute(
                            "UPDATE executions SET report_delivery_status = 'sent', "
                            "report_delivery_updated_at = ? WHERE execution_id = ?",
                            (row["delivery_ts"], row["execution_id"]),
                        )
            if "report_delivery_to" not in execution_cols:
                conn.execute("ALTER TABLE executions ADD COLUMN report_delivery_to TEXT")
            if "report_delivery_request_id" not in execution_cols:
                conn.execute("ALTER TABLE executions ADD COLUMN report_delivery_request_id TEXT")
            if "report_delivery_subject" not in execution_cols:
                conn.execute("ALTER TABLE executions ADD COLUMN report_delivery_subject TEXT")
            conn.execute(
                "UPDATE executions SET report_delivery_status = 'sent', "
                "report_delivery_updated_at = COALESCE(report_delivery_updated_at, report_attached_at, last_event_at, started_at) "
                "WHERE report_delivery_status = 'inline_pending' "
                "AND report_delivery_to IS NULL "
                "AND report_delivery_request_id IS NULL "
                "AND report_delivery_subject IS NULL"
            )
            execution_report_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(execution_reports)").fetchall()
            }
            if "source_priority" not in execution_report_cols:
                conn.execute(
                    "ALTER TABLE execution_reports ADD COLUMN source_priority INTEGER NOT NULL DEFAULT 1"
                )
                # Pre-source_priority rows predate the live-vs-legacy distinction.
                # Normalize them to legacy priority so newer live rows written after
                # upgrade can outrank them, and use chronology tie-breakers below.
                conn.execute("UPDATE execution_reports SET source_priority = 0")
            # Backfill legacy execution-local report storage into execution_reports.
            # This is idempotent and safe for partially migrated databases.
            legacy_rows = conn.execute(
                "SELECT execution_id, report_status, report_payload_json, "
                "COALESCE(report_attached_at, last_event_at, started_at) AS attached_at, rowid "
                "FROM executions "
                "WHERE report_payload_json IS NOT NULL "
                "AND NOT EXISTS ("
                "    SELECT 1 FROM execution_reports "
                "    WHERE execution_reports.execution_id = executions.execution_id "
                "      AND execution_reports.report_payload_json = executions.report_payload_json "
                "      AND execution_reports.attached_at = COALESCE(executions.report_attached_at, executions.last_event_at, executions.started_at)"
                ") "
                "ORDER BY attached_at ASC, rowid ASC"
            ).fetchall()
            for row in legacy_rows:
                conn.execute(
                    "INSERT INTO execution_reports "
                    "(execution_id, report_status, report_payload_json, attached_at, source_priority) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (
                        row["execution_id"],
                        row["report_status"],
                        row["report_payload_json"],
                        row["attached_at"],
                        0,
                    ),
                )
            conn.execute(
                "INSERT INTO runtime_lock (singleton, lock_state, since) VALUES (1, ?, ?) "
                "ON CONFLICT(singleton) DO NOTHING",
                ("idle", self._now()),
            )
            conn.execute(
                "INSERT INTO controller_state (singleton, current_task_id) VALUES (1, NULL) "
                "ON CONFLICT(singleton) DO NOTHING"
            )

    # --- Tasks ---
    def create_task(self, name: str, cwd: str) -> Task:
        task_id = self._new_id()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "INSERT INTO tasks (task_id, name, cwd) VALUES (?, ?, ?) "
                "ON CONFLICT(name) DO UPDATE SET cwd = excluded.cwd",
                (task_id, name, cwd),
            )
        return self.get_task(name)

    def create_task_if_missing(self, name: str, cwd: str) -> tuple[Task, bool]:
        task_id = self._new_id()
        created = False
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            cursor = conn.execute(
                "INSERT INTO tasks (task_id, name, cwd) VALUES (?, ?, ?) "
                "ON CONFLICT(name) DO NOTHING",
                (task_id, name, cwd),
            )
            created = cursor.rowcount > 0
        return self.get_task(name), created

    def delete_task_if_unused(self, name: str) -> None:
        task = self.get_task(name)
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT 1 FROM sessions WHERE task_id = ? LIMIT 1",
                (task.task_id,),
            ).fetchone()
            if row is not None:
                return
            conn.execute("DELETE FROM tasks WHERE task_id = ?", (task.task_id,))

    def get_task(self, name: str) -> Task:
        row = self._connect().execute(
            "SELECT task_id, name, cwd, description, latest_session_id, latest_session_is_explicit, archived "
            "FROM tasks WHERE name = ?",
            (name,),
        ).fetchone()
        if row is None:
            raise ValueError(f"unknown task: {name}")
        return Task(
            task_id=row["task_id"],
            name=row["name"],
            cwd=row["cwd"],
            description=row["description"],
            latest_session_id=row["latest_session_id"],
            latest_session_is_explicit=bool(row["latest_session_is_explicit"]),
            archived=bool(row["archived"]),
        )

    def _get_task_by_id(self, task_id: str) -> Task:
        row = self._connect().execute(
            "SELECT task_id, name, cwd, description, latest_session_id, latest_session_is_explicit, archived "
            "FROM tasks WHERE task_id = ?",
            (task_id,),
        ).fetchone()
        if row is None:
            raise ValueError(f"unknown task id: {task_id}")
        return Task(
            task_id=row["task_id"],
            name=row["name"],
            cwd=row["cwd"],
            description=row["description"],
            latest_session_id=row["latest_session_id"],
            latest_session_is_explicit=bool(row["latest_session_is_explicit"]),
            archived=bool(row["archived"]),
        )

    def find_task(self, name: str) -> Task | None:
        try:
            return self.get_task(name)
        except ValueError:
            return None

    def update_task_cwd(self, task_name: str, cwd: str) -> None:
        task = self.get_task(task_name)
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("UPDATE tasks SET cwd = ? WHERE task_id = ?", (cwd, task.task_id))

    def set_current_task(self, task_name: str) -> None:
        task = self.get_task(task_name)
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "INSERT INTO controller_state (singleton, current_task_id) VALUES (1, ?) "
                "ON CONFLICT(singleton) DO UPDATE SET current_task_id = excluded.current_task_id",
                (task.task_id,),
            )

    def get_current_task(self) -> Task | None:
        row = self._connect().execute(
            "SELECT current_task_id FROM controller_state WHERE singleton = 1"
        ).fetchone()
        if row is None or row["current_task_id"] is None:
            return None
        return self._get_task_by_id(row["current_task_id"])

    # --- Sessions ---
    def create_session(
        self,
        session_id: str,
        task_name: str,
        cwd: str,
        archived: bool = False,
        publish_latest: bool = True,
    ) -> Session:
        task = self.get_task(task_name)
        now = self._now()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "INSERT INTO sessions "
                "(session_id, task_id, codex_thread_id, cwd, status, archived, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (session_id, task.task_id, None, cwd, "idle", int(archived), now, now),
            )
            if publish_latest and (not archived or not task.latest_session_is_explicit):
                conn.execute(
                    "UPDATE tasks SET latest_session_id = ?, latest_session_is_explicit = 0 WHERE task_id = ?",
                    (session_id, task.task_id),
                )
        return self.get_session(session_id)

    def create_new_session_for_run(self, task_name: str, cwd: str) -> Session:
        return self.create_session(
            self._new_id(),
            task_name,
            cwd,
            archived=False,
            publish_latest=False,
        )

    def delete_session(self, session_id: str) -> None:
        session = self.get_session(session_id)
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "DELETE FROM sessions WHERE session_id = ?",
                (session_id,),
            )
            conn.execute(
                "UPDATE tasks SET latest_session_id = NULL, latest_session_is_explicit = 0 "
                "WHERE task_id = ? AND latest_session_id = ?",
                (session.task_id, session_id),
            )

    def get_session(self, session_id: str) -> Session:
        row = self._connect().execute(
            "SELECT session_id, task_id, codex_thread_id, cwd, status, summary, archived, created_at, updated_at "
            "FROM sessions WHERE session_id = ?",
            (session_id,),
        ).fetchone()
        if row is None:
            raise ValueError(f"unknown session: {session_id}")
        return Session(
            session_id=row["session_id"],
            task_id=row["task_id"],
            codex_thread_id=row["codex_thread_id"],
            cwd=row["cwd"],
            status=row["status"],
            summary=row["summary"],
            archived=bool(row["archived"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def get_latest_session_for_task(
        self, task_name: str, *, include_archived: bool = False
    ) -> Session | None:
        task = self.get_task(task_name)
        if task.latest_session_id:
            try:
                session = self.get_session(task.latest_session_id)
            except ValueError:
                session = None
            if session is not None and (
                include_archived
                or not session.archived
                or task.latest_session_is_explicit
            ):
                return session

        sql = "SELECT session_id FROM sessions WHERE task_id = ?"
        params: list[Any] = [task.task_id]
        if not include_archived:
            sql += " AND archived = 0"
        # Do not rely on timestamps for ordering; fall back to insertion order (rowid).
        sql += " ORDER BY rowid DESC LIMIT 1"
        row = self._connect().execute(sql, params).fetchone()
        return self.get_session(row["session_id"]) if row else None

    def archive_session(self, session_id: str) -> None:
        self.get_session(session_id)
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "UPDATE sessions SET archived = 1, updated_at = ? WHERE session_id = ?",
                (self._now(), session_id),
            )

    def unarchive_session(self, session_id: str) -> None:
        self.get_session(session_id)
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "UPDATE sessions SET archived = 0, updated_at = ? WHERE session_id = ?",
                (self._now(), session_id),
            )

    def mark_session_current(self, session_id: str) -> None:
        session = self.get_session(session_id)
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "UPDATE sessions SET updated_at = ? WHERE session_id = ?",
                (self._now(), session.session_id),
            )
            conn.execute(
                "UPDATE tasks SET latest_session_id = ?, latest_session_is_explicit = 1 WHERE task_id = ?",
                (session.session_id, session.task_id),
            )
            conn.execute(
                "INSERT INTO controller_state (singleton, current_task_id) VALUES (1, ?) "
                "ON CONFLICT(singleton) DO UPDATE SET current_task_id = excluded.current_task_id",
                (session.task_id,),
            )

    def bind_codex_thread_id(self, session_id: str, codex_thread_id: str) -> None:
        self.get_session(session_id)
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "UPDATE sessions SET codex_thread_id = ?, updated_at = ? WHERE session_id = ?",
                (codex_thread_id, self._now(), session_id),
            )

    def count_sessions(self) -> int:
        row = self._connect().execute("SELECT COUNT(1) AS n FROM sessions").fetchone()
        return int(row["n"]) if row else 0

    # --- Commands ---
    def record_command(
        self,
        source_type: str,
        sender: str,
        request_id: str,
        message_id: str,
        parsed_command: dict[str, Any],
    ) -> Command:
        command_id: str | None = None
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT command_id FROM commands WHERE source_sender = ? AND request_id = ?",
                (sender, request_id),
            ).fetchone()
            if row:
                command_id = row["command_id"]
            else:
                command_id = self._new_id()
                conn.execute(
                    "INSERT INTO commands "
                    "(command_id, source_type, source_sender, request_id, source_message_id, "
                    "parsed_command_json, status, decision_reason, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        command_id,
                        source_type,
                        sender,
                        request_id,
                        message_id,
                        self._json(parsed_command),
                        "received",
                        "",
                        self._now(),
                    ),
                )
        assert command_id is not None
        return self.get_command(command_id)

    def get_command(self, command_id: str) -> Command:
        row = self._connect().execute(
            "SELECT command_id, source_type, source_sender, request_id, source_message_id, "
            "parsed_command_json, status, decision_reason, result_summary_json, created_at, finished_at "
            "FROM commands WHERE command_id = ?",
            (command_id,),
        ).fetchone()
        if row is None:
            raise ValueError(f"unknown command: {command_id}")
        return Command(
            command_id=row["command_id"],
            source_type=row["source_type"],
            source_sender=row["source_sender"],
            request_id=row["request_id"],
            source_message_id=row["source_message_id"],
            parsed_command=self._parse_json(row["parsed_command_json"]) or {},
            status=row["status"],
            decision_reason=row["decision_reason"],
            result_summary=self._parse_json(row["result_summary_json"]),
            created_at=row["created_at"],
            finished_at=row["finished_at"],
        )

    def find_command_by_sender_request(self, sender: str, request_id: str) -> Command | None:
        row = self._connect().execute(
            "SELECT command_id FROM commands WHERE source_sender = ? AND request_id = ?",
            (sender, request_id),
        ).fetchone()
        if row is None:
            return None
        return self.get_command(str(row["command_id"]))

    def get_command_result(self, command_id: str) -> dict[str, Any] | None:
        return self.get_command(command_id).result_summary

    def mark_command_finished(
        self,
        command_id: str,
        status: str,
        result_summary: dict[str, Any] | None,
        decision_reason: str = "",
    ) -> None:
        self.get_command(command_id)
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "UPDATE commands SET status = ?, decision_reason = ?, result_summary_json = ?, finished_at = ? "
                "WHERE command_id = ?",
                (
                    status,
                    decision_reason,
                    None if result_summary is None else self._json(result_summary),
                    self._now(),
                    command_id,
                ),
            )

    def claim_command(self, command_id: str) -> bool:
        self.get_command(command_id)
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT status FROM commands WHERE command_id = ?",
                (command_id,),
            ).fetchone()
            assert row is not None
            if row["status"] != "received":
                return False
            conn.execute(
                "UPDATE commands SET status = ? WHERE command_id = ?",
                ("running", command_id),
            )
        return True

    # --- Executions ---
    def create_execution(self, command_id: str, session_id: str, *, state: str = "running") -> Execution:
        self.get_command(command_id)
        self.get_session(session_id)
        execution_id = self._new_id()
        now = self._now()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "INSERT INTO executions (execution_id, command_id, session_id, state, started_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (execution_id, command_id, session_id, state, now),
            )
        return self.get_execution(execution_id)

    def delete_execution(self, execution_id: str) -> None:
        self.get_execution(execution_id)
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("DELETE FROM executions WHERE execution_id = ?", (execution_id,))

    def get_execution(self, execution_id: str) -> Execution:
        row = self._connect().execute(
            "SELECT execution_id, command_id, session_id, pid, process_group_id, last_message_path, state, "
            "exit_reason, report_status, report_payload_json, report_attached_at, "
            "report_delivery_status, report_delivery_updated_at, report_delivery_to, "
            "report_delivery_request_id, report_delivery_subject, last_event_at, started_at, ended_at "
            "FROM executions WHERE execution_id = ?",
            (execution_id,),
        ).fetchone()
        if row is None:
            raise ValueError(f"unknown execution: {execution_id}")
        return Execution(
            execution_id=row["execution_id"],
            command_id=row["command_id"],
            session_id=row["session_id"],
            pid=row["pid"],
            process_group_id=row["process_group_id"],
            last_message_path=row["last_message_path"],
            state=row["state"],
            exit_reason=row["exit_reason"],
            report_status=row["report_status"],
            report_payload=self._parse_json(row["report_payload_json"]),
            report_attached_at=row["report_attached_at"],
            report_delivery_status=row["report_delivery_status"],
            report_delivery_updated_at=row["report_delivery_updated_at"],
            report_delivery_to=row["report_delivery_to"],
            report_delivery_request_id=row["report_delivery_request_id"],
            report_delivery_subject=row["report_delivery_subject"],
            last_event_at=row["last_event_at"],
            started_at=row["started_at"],
            ended_at=row["ended_at"],
        )

    def bind_process_identity(self, execution_id: str, pid: int, process_group_id: int) -> None:
        self.get_execution(execution_id)
        if pid <= 0:
            raise ValueError("pid must be positive")
        if process_group_id <= 0:
            raise ValueError("process_group_id must be positive")
        now = self._now()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "UPDATE executions SET pid = ?, process_group_id = ?, state = ?, last_event_at = ? "
                "WHERE execution_id = ?",
                (pid, process_group_id, "running", now, execution_id),
            )

    def finish_execution(self, execution_id: str, outcome: dict[str, Any]) -> Execution:
        self.get_execution(execution_id)
        ended_at = self._now()
        state = str(outcome.get("state") or "ended")
        exit_reason = outcome.get("exit_reason")
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "UPDATE executions SET state = ?, exit_reason = ?, ended_at = ?, last_event_at = ? "
                "WHERE execution_id = ?",
                (state, exit_reason, ended_at, ended_at, execution_id),
            )
        return self.get_execution(execution_id)

    def attach_report(
        self,
        execution_id: str,
        report: dict[str, Any],
        *,
        delivery_status: str | None = None,
        delivery_to: str | None = None,
        delivery_request_id: str | None = None,
        delivery_subject: str | None = None,
    ) -> None:
        self.get_execution(execution_id)
        now = self._now()
        report_status = report.get("execution_status")
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            # Insert into a dedicated report log so "latest report" has a true monotonic ordering key.
            conn.execute(
                "INSERT INTO execution_reports "
                "(execution_id, report_status, report_payload_json, attached_at, source_priority) "
                "VALUES (?, ?, ?, ?, ?)",
                (execution_id, report_status, self._json(report), now, 1),
            )
            if delivery_status is None:
                if (
                    delivery_to is None
                    and delivery_request_id is None
                    and delivery_subject is None
                ):
                    conn.execute(
                        "UPDATE executions SET report_status = ?, report_payload_json = ?, report_attached_at = ?, last_event_at = ? "
                        "WHERE execution_id = ?",
                        (report_status, self._json(report), now, now, execution_id),
                    )
                else:
                    conn.execute(
                        "UPDATE executions SET report_status = ?, report_payload_json = ?, report_attached_at = ?, "
                        "report_delivery_to = ?, report_delivery_request_id = ?, report_delivery_subject = ?, last_event_at = ? "
                        "WHERE execution_id = ?",
                        (
                            report_status,
                            self._json(report),
                            now,
                            delivery_to,
                            delivery_request_id,
                            delivery_subject,
                            now,
                            execution_id,
                        ),
                    )
            else:
                conn.execute(
                    "UPDATE executions SET report_status = ?, report_payload_json = ?, report_attached_at = ?, "
                    "report_delivery_status = ?, report_delivery_updated_at = ?, "
                    "report_delivery_to = ?, report_delivery_request_id = ?, report_delivery_subject = ?, last_event_at = ? "
                    "WHERE execution_id = ?",
                    (
                        report_status,
                        self._json(report),
                        now,
                        delivery_status,
                        now,
                        delivery_to,
                        delivery_request_id,
                        delivery_subject,
                        now,
                        execution_id,
                    ),
                )

    def list_nonterminal_executions(self) -> list[Execution]:
        rows = self._connect().execute(
            "SELECT execution_id FROM executions WHERE ended_at IS NULL ORDER BY started_at ASC"
        ).fetchall()
        return [self.get_execution(row["execution_id"]) for row in rows]

    def latest_execution_report(self) -> dict[str, Any] | None:
        row = self._connect().execute(
            "SELECT execution_reports.report_payload_json "
            "FROM execution_reports "
            "LEFT JOIN executions ON executions.execution_id = execution_reports.execution_id "
            "ORDER BY execution_reports.attached_at DESC, "
            "execution_reports.source_priority DESC, "
            "CASE WHEN execution_reports.source_priority = 1 THEN execution_reports.report_id ELSE 0 END DESC, "
            "CASE WHEN execution_reports.source_priority = 0 THEN executions.started_at ELSE '' END DESC, "
            "execution_reports.report_id DESC "
            "LIMIT 1"
        ).fetchone()
        if row is None:
            # Backward-compat fallback (should be migrated on initialize).
            legacy = self._connect().execute(
                "SELECT report_payload_json FROM executions WHERE report_payload_json IS NOT NULL "
                "ORDER BY report_attached_at DESC, rowid DESC LIMIT 1"
            ).fetchone()
            if legacy is None:
                return None
            return self._parse_json(legacy["report_payload_json"])
        return self._parse_json(row["report_payload_json"])

    def execution_reports_for(self, execution_id: str) -> list[dict[str, Any]]:
        rows = self._connect().execute(
            "SELECT report_payload_json FROM execution_reports WHERE execution_id = ? ORDER BY report_id ASC",
            (execution_id,),
        ).fetchall()
        reports: list[dict[str, Any]] = []
        for row in rows:
            parsed = self._parse_json(row["report_payload_json"])
            if isinstance(parsed, dict):
                reports.append(parsed)
        return reports

    def list_report_delivery_candidates(self) -> list[Execution]:
        rows = self._connect().execute(
            "SELECT execution_id FROM executions "
            "WHERE report_payload_json IS NOT NULL "
            "AND COALESCE(report_delivery_status, '') != 'sent' "
            "ORDER BY COALESCE(report_attached_at, started_at) ASC"
        ).fetchall()
        return [self.get_execution(str(row["execution_id"])) for row in rows]

    def mark_report_inline_pending(
        self,
        execution_id: str,
        *,
        to_address: str,
        request_id: str,
        subject: str,
    ) -> None:
        self.get_execution(execution_id)
        now = self._now()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "UPDATE executions SET report_delivery_status = ?, report_delivery_updated_at = ?, "
                "report_delivery_to = ?, report_delivery_request_id = ?, report_delivery_subject = ? "
                "WHERE execution_id = ?",
                ("inline_pending", now, to_address, request_id, subject, execution_id),
            )

    def claim_report_delivery(self, execution_id: str) -> bool:
        self.get_execution(execution_id)
        now = self._now()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT report_delivery_status, report_delivery_updated_at "
                "FROM executions WHERE execution_id = ?",
                (execution_id,),
            ).fetchone()
            assert row is not None
            status = row["report_delivery_status"]
            updated_at = row["report_delivery_updated_at"]
            claimable = status is None
            if status == "sending":
                try:
                    last_update = datetime.fromisoformat(str(updated_at))
                except (TypeError, ValueError):
                    claimable = True
                else:
                    claimable = (
                        datetime.now(timezone.utc) - last_update
                    ).total_seconds() >= _REPORT_DELIVERY_STALE_SECONDS
            if status == "inline_pending":
                try:
                    last_update = datetime.fromisoformat(str(updated_at))
                except (TypeError, ValueError):
                    claimable = True
                else:
                    claimable = (
                        datetime.now(timezone.utc) - last_update
                    ).total_seconds() >= _REPORT_DELIVERY_STALE_SECONDS
            if not claimable:
                return False
            cursor = conn.execute(
                "UPDATE executions SET report_delivery_status = ?, report_delivery_updated_at = ? "
                "WHERE execution_id = ?",
                ("sending", now, execution_id),
            )
        return cursor.rowcount > 0

    def mark_report_delivered(self, execution_id: str) -> None:
        self.get_execution(execution_id)
        now = self._now()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "UPDATE executions SET report_delivery_status = ?, report_delivery_updated_at = ? "
                "WHERE execution_id = ?",
                ("sent", now, execution_id),
            )

    def reset_report_delivery(self, execution_id: str) -> None:
        self.get_execution(execution_id)
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "UPDATE executions SET report_delivery_status = NULL, report_delivery_updated_at = NULL "
                "WHERE execution_id = ? AND report_delivery_status IN (?, ?)",
                (execution_id, "sending", "inline_pending"),
            )

    def get_active_execution(self) -> Execution | None:
        lock = self.get_runtime_lock()
        if lock.active_execution_id is None:
            return None
        try:
            return self.get_execution(lock.active_execution_id)
        except ValueError:
            return None

    # --- Runtime Lock ---
    def set_lock_state(
        self,
        *,
        active_task_id: str | None | object = _UNSET,
        active_session_id: str | None | object = _UNSET,
        active_command_id: str | None | object = _UNSET,
        active_execution_id: str | None | object = _UNSET,
        lock_state: str,
        heartbeat_at: str | None | object = _UNSET,
    ) -> None:
        now = self._now()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute(
                "SELECT active_task_id, active_session_id, active_command_id, active_execution_id, lock_state, heartbeat_at, since "
                "FROM runtime_lock WHERE singleton = 1"
            ).fetchone()
            if existing is None:
                conn.execute(
                    "INSERT INTO runtime_lock (singleton, lock_state, since) VALUES (1, ?, ?)",
                    ("idle", now),
                )
                existing = conn.execute(
                    "SELECT active_task_id, active_session_id, active_command_id, active_execution_id, lock_state, heartbeat_at, since "
                    "FROM runtime_lock WHERE singleton = 1"
                ).fetchone()
            task_is_explicit = active_task_id is not _UNSET
            session_is_explicit = active_session_id is not _UNSET
            command_is_explicit = active_command_id is not _UNSET
            execution_is_explicit = active_execution_id is not _UNSET

            task_id = existing["active_task_id"] if not task_is_explicit else active_task_id
            session_id = (
                existing["active_session_id"]
                if not session_is_explicit
                else active_session_id
            )
            command_id = (
                existing["active_command_id"]
                if not command_is_explicit
                else active_command_id
            )
            execution_id = (
                existing["active_execution_id"]
                if not execution_is_explicit
                else active_execution_id
            )
            hb = existing["heartbeat_at"] if heartbeat_at is _UNSET else heartbeat_at

            def derive_lock_tuple_from_execution(
                execution_ref: str,
            ) -> tuple[str, str, str | None]:
                execution_row = conn.execute(
                    "SELECT command_id, session_id FROM executions WHERE execution_id = ?",
                    (execution_ref,),
                ).fetchone()
                if execution_row is None:
                    raise ValueError(f"unknown execution: {execution_ref}")
                derived_command_id = execution_row["command_id"]
                derived_session_id = execution_row["session_id"]
                session_row = conn.execute(
                    "SELECT task_id FROM sessions WHERE session_id = ?",
                    (derived_session_id,),
                ).fetchone()
                derived_task_id = session_row["task_id"] if session_row else None
                return derived_command_id, derived_session_id, derived_task_id

            if lock_state == "idle":
                task_id = None
                session_id = None
                command_id = None
                execution_id = None
                hb = None
            else:
                if task_is_explicit and task_id is not None:
                    task_row = conn.execute(
                        "SELECT 1 FROM tasks WHERE task_id = ?",
                        (task_id,),
                    ).fetchone()
                    if task_row is None:
                        raise ValueError(f"unknown task id: {task_id}")
                if session_is_explicit and session_id is not None:
                    session_row = conn.execute(
                        "SELECT 1 FROM sessions WHERE session_id = ?",
                        (session_id,),
                    ).fetchone()
                    if session_row is None:
                        raise ValueError(f"unknown session: {session_id}")
                if command_is_explicit and command_id is not None:
                    command_row = conn.execute(
                        "SELECT 1 FROM commands WHERE command_id = ?",
                        (command_id,),
                    ).fetchone()
                    if command_row is None:
                        raise ValueError(f"unknown command: {command_id}")

                if execution_is_explicit:
                    if execution_id is None:
                        if not command_is_explicit:
                            command_id = None
                        if not session_is_explicit:
                            session_id = None
                        if not task_is_explicit:
                            task_id = None
                    else:
                        (
                            derived_command_id,
                            derived_session_id,
                            derived_task_id,
                        ) = derive_lock_tuple_from_execution(execution_id)
                        if command_is_explicit and command_id != derived_command_id:
                            raise ValueError("active_command_id does not match active_execution_id")
                        if session_is_explicit and session_id != derived_session_id:
                            raise ValueError("active_session_id does not match active_execution_id")
                        if task_is_explicit and task_id != derived_task_id:
                            raise ValueError("active_task_id does not match active_execution_id")
                        command_id = derived_command_id
                        session_id = derived_session_id
                        task_id = derived_task_id

                elif session_is_explicit:
                    execution_id = None
                    if not command_is_explicit:
                        command_id = None
                    if session_id is None:
                        if not task_is_explicit:
                            task_id = None
                    else:
                        session_row = conn.execute(
                            "SELECT task_id FROM sessions WHERE session_id = ?",
                            (session_id,),
                        ).fetchone()
                        assert session_row is not None
                        derived_task_id = session_row["task_id"]
                        if task_is_explicit and task_id != derived_task_id:
                            raise ValueError("active_task_id does not match active_session_id")
                        task_id = derived_task_id

                elif task_is_explicit:
                    if not session_is_explicit:
                        session_id = None
                    if not command_is_explicit:
                        command_id = None
                    if not execution_is_explicit:
                        execution_id = None

                elif command_is_explicit and not execution_is_explicit:
                    if not session_is_explicit:
                        session_id = None
                    if not task_is_explicit:
                        task_id = None
                    execution_id = None

                if lock_state == "running":
                    if execution_id is None:
                        raise ValueError("running lock state requires active_execution_id")
                    (
                        derived_command_id,
                        derived_session_id,
                        derived_task_id,
                    ) = derive_lock_tuple_from_execution(execution_id)
                    if command_is_explicit and command_id != derived_command_id:
                        raise ValueError("active_command_id does not match active_execution_id")
                    if session_is_explicit and session_id != derived_session_id:
                        raise ValueError("active_session_id does not match active_execution_id")
                    if task_is_explicit and task_id != derived_task_id:
                        raise ValueError("active_task_id does not match active_execution_id")
                    command_id = derived_command_id
                    session_id = derived_session_id
                    task_id = derived_task_id

            conn.execute(
                "UPDATE runtime_lock SET active_task_id = ?, active_session_id = ?, active_command_id = ?, "
                "active_execution_id = ?, lock_state = ?, heartbeat_at = ?, since = ? "
                "WHERE singleton = 1",
                (task_id, session_id, command_id, execution_id, lock_state, hb, now),
            )
        self._lock_history.append(lock_state)

    def get_runtime_lock(self) -> RuntimeLock:
        row = self._connect().execute(
            "SELECT active_task_id, active_session_id, active_command_id, active_execution_id, lock_state, heartbeat_at, since "
            "FROM runtime_lock WHERE singleton = 1"
        ).fetchone()
        if row is None:
            now = self._now()
            return RuntimeLock(
                active_task_id=None,
                active_session_id=None,
                active_command_id=None,
                active_execution_id=None,
                lock_state="idle",
                heartbeat_at=None,
                since=now,
            )
        return RuntimeLock(
            active_task_id=row["active_task_id"],
            active_session_id=row["active_session_id"],
            active_command_id=row["active_command_id"],
            active_execution_id=row["active_execution_id"],
            lock_state=row["lock_state"],
            heartbeat_at=row["heartbeat_at"],
            since=row["since"],
        )

    def transfer_lock_to(
        self,
        execution_id: str,
        *,
        lock_state: str,
        expected_lock_state: str | None = None,
        expected_previous_execution_id: str | None | object = _UNSET,
    ) -> bool:
        execution = self.get_execution(execution_id)
        session = self.get_session(execution.session_id)
        now = self._now()
        updated = False
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            where_clause = "singleton = 1"
            params: list[Any] = [
                session.task_id,
                session.session_id,
                execution.command_id,
                execution.execution_id,
                lock_state,
                now,
                now,
            ]
            if expected_lock_state is not None:
                where_clause += " AND lock_state = ?"
                params.append(expected_lock_state)
            if expected_previous_execution_id is not _UNSET:
                if expected_previous_execution_id is None:
                    where_clause += " AND active_execution_id IS NULL"
                else:
                    where_clause += " AND active_execution_id = ?"
                    params.append(expected_previous_execution_id)
            cursor = conn.execute(
                "UPDATE runtime_lock SET active_task_id = ?, active_session_id = ?, active_command_id = ?, "
                "active_execution_id = ?, lock_state = ?, heartbeat_at = ?, since = ? "
                f"WHERE {where_clause}",
                params,
            )
            updated = cursor.rowcount > 0
        if updated:
            self._lock_history.append(lock_state)
        return updated

    def clear_lock(self, *, expected_execution_id: str | None | object = _UNSET) -> bool:
        now = self._now()
        updated = False
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            where_clause = "singleton = 1"
            params: list[Any] = ["idle", now]
            if expected_execution_id is not _UNSET:
                if expected_execution_id is None:
                    where_clause += " AND active_execution_id IS NULL"
                else:
                    where_clause += " AND active_execution_id = ?"
                    params.append(expected_execution_id)
            cursor = conn.execute(
                "UPDATE runtime_lock SET active_task_id = NULL, active_session_id = NULL, "
                "active_command_id = NULL, active_execution_id = NULL, lock_state = ?, heartbeat_at = NULL, since = ? "
                f"WHERE {where_clause}",
                params,
            )
            updated = cursor.rowcount > 0
        if updated:
            self._lock_history.append("idle")
        return updated

    def lock_history(self) -> list[str]:
        return list(self._lock_history)

    # --- Convenience listing APIs used by later layers ---
    def list_sessions(self, *, include_archived: bool = False) -> list[Session]:
        sql = "SELECT session_id FROM sessions"
        params: list[Any] = []
        if not include_archived:
            sql += " WHERE archived = 0"
        sql += " ORDER BY updated_at DESC"
        rows = self._connect().execute(sql, params).fetchall()
        return [self.get_session(row["session_id"]) for row in rows]

    def list_tasks(self, *, include_archived: bool = False) -> list[Task]:
        sql = "SELECT name FROM tasks"
        if not include_archived:
            sql += " WHERE archived = 0"
        sql += " ORDER BY name ASC"
        rows = self._connect().execute(sql).fetchall()
        return [self.get_task(row["name"]) for row in rows]
