# Mail Controller V1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the first working outbound-only Codex mail controller with an email adapter, single-active-execution controller, CLI runner, required bootstrap skill, structured reporting, and remote recovery.

**Architecture:** Implement a small Python service with four clear units: email adapter, controller, CLI runner, and SQLite state store. The controller owns all orchestration and lock transitions; the runner only starts/resumes/interupts Codex; the email adapter only parses and replies to `[codex-command]` messages. The bootstrap skill and context files make resumed sessions behave consistently without depending on runtime hot reload.

**Tech Stack:** Python 3.12, standard library (`sqlite3`, `subprocess`, `imaplib`, `smtplib`, `email`, `argparse`, `json`), `pytest`

---

## Implementation Notes

- The current workspace is not a git repository. Task 1 initializes git so the later commit steps are real.
- V1 uses exact task names and exact session identifiers. Do not add fuzzy alias resolution.
- V1 uses IMAP polling for inbound mail and SMTP for replies.
- V1 treats `(sender, request_id)` as the idempotency key for state-changing execution.
- V1 uses process-group signals for CLI interrupt: `SIGINT`, then `SIGTERM`, then `SIGKILL`.
- V1 accepts mail only when sender allowlist, subject prefix, top-level envelope, and shared secret all match.

## Planned File Structure

- Create: `/home/zhaochen/mail.codex/.gitignore`
  - Ignore `.venv`, `__pycache__`, `.pytest_cache`, runtime state, mail secrets, and generated context files.
- Create: `/home/zhaochen/mail.codex/pyproject.toml`
  - Package metadata, editable install, `pytest`, console script entrypoint.
- Create: `/home/zhaochen/mail.codex/README.md`
  - Quickstart, env vars, CLI examples.
- Create: `/home/zhaochen/mail.codex/docs/operations/email-setup.md`
  - IMAP/SMTP mailbox setup and safe operation notes.
- Create: `/home/zhaochen/mail.codex/schemas/final_report.schema.json`
  - JSON schema passed to `codex exec --output-schema`.
- Create: `/home/zhaochen/mail.codex/skills/mail-controller-execution/SKILL.md`
  - Repo-owned source for the required bootstrap skill.
- Create: `/home/zhaochen/mail.codex/scripts/install_skill.sh`
  - Installs or syncs the bootstrap skill into Codex’s skill directory.
- Create: `/home/zhaochen/mail.codex/src/mail_controller/__init__.py`
  - Package version and exports.
- Create: `/home/zhaochen/mail.codex/src/mail_controller/cli.py`
  - Top-level argparse CLI.
- Create: `/home/zhaochen/mail.codex/src/mail_controller/config.py`
  - Environment-backed configuration loader.
- Create: `/home/zhaochen/mail.codex/src/mail_controller/models.py`
  - Dataclasses and enums for commands, tasks, sessions, executions, lock state, reports.
- Create: `/home/zhaochen/mail.codex/src/mail_controller/store.py`
  - SQLite repository and transactional state transitions.
- Create: `/home/zhaochen/mail.codex/src/mail_controller/schema.sql`
  - SQLite schema for tasks, sessions, commands, executions, lock state.
- Create: `/home/zhaochen/mail.codex/src/mail_controller/parser.py`
  - Plain-text command envelope parser and validation.
- Create: `/home/zhaochen/mail.codex/src/mail_controller/bootstrap.py`
  - Skill preflight, prompt preamble builder, schema path helpers.
- Create: `/home/zhaochen/mail.codex/src/mail_controller/context.py`
  - `execution_context.json`, `task_context.md`, `checkpoint.md` writers.
- Create: `/home/zhaochen/mail.codex/src/mail_controller/reporting.py`
  - Codex final report parsing and controller fallback report building.
- Create: `/home/zhaochen/mail.codex/src/mail_controller/runner.py`
  - `codex exec` / `codex exec resume` process-group runner with JSON event capture.
- Create: `/home/zhaochen/mail.codex/src/mail_controller/controller.py`
  - Command resolution, conflict handling, stale-lock reconciliation, force handoff.
- Create: `/home/zhaochen/mail.codex/src/mail_controller/email_adapter.py`
  - IMAP polling, RFC822 parsing, SMTP replies.
- Create: `/home/zhaochen/mail.codex/src/mail_controller/service.py`
  - Poll-once and long-running service loop wiring adapter, controller, runner, store.
- Create: `/home/zhaochen/mail.codex/tests/conftest.py`
  - Shared fixtures for temp directories, temp DBs, fake config.
- Create: `/home/zhaochen/mail.codex/tests/fakes.py`
  - Fake runner, fake adapter, fake clock helpers for controller tests.
- Create: `/home/zhaochen/mail.codex/tests/fixtures/mail/valid_status.eml`
  - Sample valid mail body with `[codex-command]`.
- Create: `/home/zhaochen/mail.codex/tests/fixtures/mail/quoted_old_command.eml`
  - Sample quoted command that must not trigger.
- Create: `/home/zhaochen/mail.codex/tests/scripts/fake_codex_jsonl.py`
  - Fake child process for runner JSONL tests.
- Create: `/home/zhaochen/mail.codex/tests/scripts/long_running_child.py`
  - Long-running child used to verify signal escalation.
- Create: `/home/zhaochen/mail.codex/tests/test_cli_smoke.py`
- Create: `/home/zhaochen/mail.codex/tests/test_config.py`
- Create: `/home/zhaochen/mail.codex/tests/test_models.py`
- Create: `/home/zhaochen/mail.codex/tests/test_store.py`
- Create: `/home/zhaochen/mail.codex/tests/test_parser.py`
- Create: `/home/zhaochen/mail.codex/tests/test_bootstrap.py`
- Create: `/home/zhaochen/mail.codex/tests/test_context.py`
- Create: `/home/zhaochen/mail.codex/tests/test_reporting.py`
- Create: `/home/zhaochen/mail.codex/tests/test_runner.py`
- Create: `/home/zhaochen/mail.codex/tests/test_controller.py`
- Create: `/home/zhaochen/mail.codex/tests/test_email_adapter.py`
- Create: `/home/zhaochen/mail.codex/tests/test_service_cli.py`
- Create: `/home/zhaochen/mail.codex/tests/test_e2e_mail_flow.py`

## Task 1: Bootstrap The Workspace

**Files:**
- Create: `/home/zhaochen/mail.codex/.gitignore`
- Create: `/home/zhaochen/mail.codex/pyproject.toml`
- Create: `/home/zhaochen/mail.codex/src/mail_controller/__init__.py`
- Create: `/home/zhaochen/mail.codex/src/mail_controller/cli.py`
- Create: `/home/zhaochen/mail.codex/tests/test_cli_smoke.py`
- Modify: `/home/zhaochen/mail.codex/README.md`
- Test: `/home/zhaochen/mail.codex/tests/test_cli_smoke.py`

- [ ] **Step 1: Initialize git, package directories, and editable Python environment**

Run:

```bash
git init
mkdir -p src/mail_controller tests tests/fixtures/mail tests/scripts schemas skills/mail-controller-execution docs/operations scripts
python -m venv .venv
.venv/bin/pip install --upgrade pip setuptools wheel pytest
```

Expected: Git repository exists and `.venv` is ready.

- [ ] **Step 2: Write the failing CLI smoke test**

```python
from mail_controller.cli import build_parser


def test_build_parser_exposes_v1_subcommands():
    parser = build_parser()
    subparsers = next(
        action for action in parser._actions if getattr(action, "dest", None) == "command"
    )
    names = set(subparsers.choices)
    assert {"poll-once", "serve", "recover"} <= names
```

- [ ] **Step 3: Run the smoke test to verify it fails**

Run:

```bash
.venv/bin/python -m pytest tests/test_cli_smoke.py -q
```

Expected: FAIL with `ModuleNotFoundError` or missing `build_parser`.

- [ ] **Step 4: Add minimal package metadata and CLI parser**

```toml
[project]
name = "mail-controller"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = []

[project.optional-dependencies]
dev = ["pytest>=8.0"]

[project.scripts]
mail-controller = "mail_controller.cli:main"

[tool.pytest.ini_options]
pythonpath = ["src"]
testpaths = ["tests"]
```

```python
import argparse


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="mail-controller")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("poll-once")
    subparsers.add_parser("serve")
    subparsers.add_parser("recover")
    return parser


def main(argv: list[str] | None = None) -> int:
    build_parser().parse_args(argv)
    return 0
```

- [ ] **Step 5: Install editable package and rerun the smoke test**

Run:

```bash
.venv/bin/pip install -e .[dev]
.venv/bin/python -m pytest tests/test_cli_smoke.py -q
```

Expected: PASS

- [ ] **Step 6: Commit the scaffold**

```bash
git add .gitignore pyproject.toml src/mail_controller/__init__.py src/mail_controller/cli.py tests/test_cli_smoke.py
git commit -m "chore: scaffold mail controller project"
```

## Task 2: Define Config, Domain Models, And Final Report Schema

**Files:**
- Create: `/home/zhaochen/mail.codex/src/mail_controller/config.py`
- Create: `/home/zhaochen/mail.codex/src/mail_controller/models.py`
- Create: `/home/zhaochen/mail.codex/schemas/final_report.schema.json`
- Create: `/home/zhaochen/mail.codex/tests/test_config.py`
- Create: `/home/zhaochen/mail.codex/tests/test_models.py`
- Test: `/home/zhaochen/mail.codex/tests/test_config.py`
- Test: `/home/zhaochen/mail.codex/tests/test_models.py`

- [ ] **Step 1: Write failing config and model tests**

```python
import os
import pytest

from mail_controller.config import ConfigError, load_config
from mail_controller.models import FinalReport


def test_load_config_requires_shared_secret(monkeypatch):
    monkeypatch.delenv("MAIL_CONTROLLER_SHARED_SECRET", raising=False)
    with pytest.raises(ConfigError):
        load_config()


def test_load_config_parses_mail_security_settings(monkeypatch):
    monkeypatch.setenv("MAIL_CONTROLLER_SHARED_SECRET", "s3cr3t")
    monkeypatch.setenv("MAIL_CONTROLLER_ALLOWED_SENDERS", "ops@example.com,alerts@example.com")
    monkeypatch.setenv("MAIL_CONTROLLER_SUBJECT_PREFIX", "[codex]")
    config = load_config()
    assert config.allowed_senders == {"ops@example.com", "alerts@example.com"}
    assert config.subject_prefix == "[codex]"


def test_final_report_requires_bootstrap_flag():
    payload = {
        "execution_status": "completed",
        "report_source": "codex_final",
        "summary": "done",
        "current_task": "task-a",
        "current_session": "session-a",
        "cwd": "/tmp/task-a",
        "last_known_action": "wrote tests",
        "artifacts_or_changes": [],
        "next_recommended_action": [],
        "needs_attention": False,
    }
    with pytest.raises(ValueError):
        FinalReport.from_dict(payload)
```

- [ ] **Step 2: Run the config/model tests to verify they fail**

Run:

```bash
.venv/bin/python -m pytest tests/test_config.py tests/test_models.py -q
```

Expected: FAIL with missing modules/classes.

- [ ] **Step 3: Implement config loader, enums, dataclasses, and final report schema**

```python
from dataclasses import dataclass
from pathlib import Path
import os


class ConfigError(RuntimeError):
    pass


@dataclass(frozen=True)
class Config:
    shared_secret: str
    state_db_path: Path
    runtime_dir: Path
    codex_bin: str
    codex_skill_dir: Path
    imap_host: str
    imap_port: int
    imap_user: str
    imap_password: str
    imap_folder: str
    smtp_host: str
    smtp_port: int
    smtp_user: str
    smtp_password: str
    smtp_from: str
    allowed_senders: set[str]
    subject_prefix: str
    poll_interval_seconds: int
    interrupt_grace_seconds: float
    interrupt_hard_stop_seconds: float


def load_config() -> Config:
    shared_secret = os.getenv("MAIL_CONTROLLER_SHARED_SECRET")
    if not shared_secret:
        raise ConfigError("MAIL_CONTROLLER_SHARED_SECRET is required")
    return Config(
        shared_secret=shared_secret,
        state_db_path=Path(os.getenv("MAIL_CONTROLLER_STATE_DB", "runtime/state.db")),
        runtime_dir=Path(os.getenv("MAIL_CONTROLLER_RUNTIME_DIR", "runtime")),
        codex_bin=os.getenv("MAIL_CONTROLLER_CODEX_BIN", "codex"),
        codex_skill_dir=Path(os.getenv("MAIL_CONTROLLER_CODEX_SKILL_DIR", os.path.expanduser("~/.codex/skills"))),
        imap_host=os.getenv("MAIL_CONTROLLER_IMAP_HOST", ""),
        imap_port=int(os.getenv("MAIL_CONTROLLER_IMAP_PORT", "993")),
        imap_user=os.getenv("MAIL_CONTROLLER_IMAP_USER", ""),
        imap_password=os.getenv("MAIL_CONTROLLER_IMAP_PASSWORD", ""),
        imap_folder=os.getenv("MAIL_CONTROLLER_IMAP_FOLDER", "INBOX"),
        smtp_host=os.getenv("MAIL_CONTROLLER_SMTP_HOST", ""),
        smtp_port=int(os.getenv("MAIL_CONTROLLER_SMTP_PORT", "465")),
        smtp_user=os.getenv("MAIL_CONTROLLER_SMTP_USER", ""),
        smtp_password=os.getenv("MAIL_CONTROLLER_SMTP_PASSWORD", ""),
        smtp_from=os.getenv("MAIL_CONTROLLER_SMTP_FROM", ""),
        allowed_senders={item.strip() for item in os.getenv("MAIL_CONTROLLER_ALLOWED_SENDERS", "").split(",") if item.strip()},
        subject_prefix=os.getenv("MAIL_CONTROLLER_SUBJECT_PREFIX", "[codex]"),
        poll_interval_seconds=int(os.getenv("MAIL_CONTROLLER_POLL_INTERVAL_SECONDS", "30")),
        interrupt_grace_seconds=float(os.getenv("MAIL_CONTROLLER_INTERRUPT_GRACE_SECONDS", "5")),
        interrupt_hard_stop_seconds=float(os.getenv("MAIL_CONTROLLER_INTERRUPT_HARD_STOP_SECONDS", "2")),
    )
```

```python
@dataclass(frozen=True)
class FinalReport:
    execution_status: str
    report_source: str
    bootstrap_skill_loaded: bool
    summary: str
    current_task: str
    current_session: str
    cwd: str
    last_known_action: str
    artifacts_or_changes: list[str]
    next_recommended_action: list[str]
    needs_attention: bool

    @classmethod
    def from_dict(cls, payload: dict) -> "FinalReport":
        if "bootstrap_skill_loaded" not in payload:
            raise ValueError("bootstrap_skill_loaded is required")
        return cls(**payload)
```

- [ ] **Step 4: Run the config/model tests to verify they pass**

Run:

```bash
.venv/bin/python -m pytest tests/test_config.py tests/test_models.py -q
```

Expected: PASS

- [ ] **Step 5: Commit the config/model layer**

```bash
git add src/mail_controller/config.py src/mail_controller/models.py schemas/final_report.schema.json tests/test_config.py tests/test_models.py
git commit -m "feat: add config and domain models"
```

## Task 3: Build SQLite State Store And Transactional Locking

**Files:**
- Create: `/home/zhaochen/mail.codex/src/mail_controller/schema.sql`
- Create: `/home/zhaochen/mail.codex/src/mail_controller/store.py`
- Create: `/home/zhaochen/mail.codex/tests/test_store.py`
- Test: `/home/zhaochen/mail.codex/tests/test_store.py`

- [ ] **Step 1: Write failing store tests for task/session/execution/lock behavior**

```python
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
```

- [ ] **Step 2: Run the store tests to verify they fail**

Run:

```bash
.venv/bin/python -m pytest tests/test_store.py -q
```

Expected: FAIL with missing `Store`.

- [ ] **Step 3: Implement schema and repository methods with explicit transactions**

```sql
CREATE TABLE IF NOT EXISTS tasks (
    task_id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    cwd TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    latest_session_id TEXT,
    archived INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS sessions (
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

CREATE TABLE IF NOT EXISTS commands (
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

CREATE TABLE IF NOT EXISTS executions (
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
    last_event_at TEXT,
    started_at TEXT NOT NULL,
    ended_at TEXT
);

CREATE TABLE IF NOT EXISTS runtime_lock (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    active_task_id TEXT,
    active_session_id TEXT,
    active_command_id TEXT,
    active_execution_id TEXT,
    lock_state TEXT NOT NULL,
    heartbeat_at TEXT,
    since TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS controller_state (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    current_task_id TEXT
);
```

```python
def create_task(self, name: str, cwd: str):
    task_id = self._new_id()
    with self._connect() as conn:
        conn.execute(
            "INSERT INTO tasks (task_id, name, cwd) VALUES (?, ?, ?) ON CONFLICT(name) DO UPDATE SET cwd = excluded.cwd",
            (task_id, name, cwd),
        )
    return self.get_task(name)


def set_current_task(self, task_name: str):
    task = self.get_task(task_name)
    with self._connect() as conn:
        conn.execute(
            "INSERT INTO controller_state (singleton, current_task_id) VALUES (1, ?) ON CONFLICT(singleton) DO UPDATE SET current_task_id = excluded.current_task_id",
            (task.task_id,),
        )


def create_session(self, session_id: str, task_name: str, cwd: str, archived: bool = False):
    task = self.get_task(task_name)
    with self._connect() as conn:
        conn.execute(
            "INSERT INTO sessions (session_id, task_id, codex_thread_id, cwd, status, archived, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (session_id, task.task_id, None, cwd, "idle", int(archived), self._now(), self._now()),
        )
        conn.execute("UPDATE tasks SET latest_session_id = ? WHERE task_id = ?", (session_id, task.task_id))
    return self.get_session(session_id)


def create_new_session_for_run(self, task_name: str, cwd: str):
    session_id = self._new_id()
    return self.create_session(session_id, task_name, cwd, archived=False)


def archive_session(self, session_id: str):
    with self._connect() as conn:
        conn.execute("UPDATE sessions SET archived = 1, updated_at = ? WHERE session_id = ?", (self._now(), session_id))


def get_latest_session_for_task(self, task_name: str, include_archived: bool = False):
    task = self.get_task(task_name)
    sql = "SELECT session_id FROM sessions WHERE task_id = ?"
    params = [task.task_id]
    if not include_archived:
        sql += " AND archived = 0"
    sql += " ORDER BY updated_at DESC LIMIT 1"
    row = self._connect().execute(sql, params).fetchone()
    return self.get_session(row["session_id"]) if row else None


def unarchive_session(self, session_id: str):
    with self._connect() as conn:
        conn.execute("UPDATE sessions SET archived = 0, updated_at = ? WHERE session_id = ?", (self._now(), session_id))


def mark_session_current(self, session_id: str):
    session = self.get_session(session_id)
    with self._connect() as conn:
        conn.execute(
            "UPDATE tasks SET latest_session_id = ? WHERE task_id = ?",
            (session.session_id, session.task_id),
        )
        conn.execute(
            "INSERT INTO controller_state (singleton, current_task_id) VALUES (1, ?) ON CONFLICT(singleton) DO UPDATE SET current_task_id = excluded.current_task_id",
            (session.task_id,),
        )


def bind_codex_thread_id(self, session_id: str, codex_thread_id: str):
    with self._connect() as conn:
        conn.execute(
            "UPDATE sessions SET codex_thread_id = ?, updated_at = ? WHERE session_id = ?",
            (codex_thread_id, self._now(), session_id),
        )


def bind_process_identity(self, execution_id: str, pid: int, process_group_id: int):
    with self._connect() as conn:
        conn.execute(
            "UPDATE executions SET pid = ?, process_group_id = ? WHERE execution_id = ?",
            (pid, process_group_id, execution_id),
        )


def record_command(self, source_type, sender, request_id, message_id, parsed_command):
    with self._connect() as conn:
        row = conn.execute(
            "SELECT command_id FROM commands WHERE source_sender = ? AND request_id = ?",
            (sender, request_id),
        ).fetchone()
        if row:
            return self.get_command(row["command_id"])
        command_id = self._new_id()
        conn.execute(
            "INSERT INTO commands (command_id, source_type, source_sender, request_id, source_message_id, parsed_command_json, status, decision_reason, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (command_id, source_type, sender, request_id, message_id, self._json(parsed_command), "received", "", self._now()),
        )
        return self.get_command(command_id)


def mark_command_finished(self, command_id: str, status: str, result_summary: dict, decision_reason: str = ""):
    with self._connect() as conn:
        conn.execute(
            "UPDATE commands SET status = ?, decision_reason = ?, result_summary_json = ?, finished_at = ? WHERE command_id = ?",
            (status, decision_reason, self._json(result_summary), self._now(), command_id),
        )
```

- [ ] **Step 4: Run the store tests to verify they pass**

Run:

```bash
.venv/bin/python -m pytest tests/test_store.py -q
```

Expected: PASS

- [ ] **Step 5: Commit the state store**

```bash
git add src/mail_controller/schema.sql src/mail_controller/store.py tests/test_store.py
git commit -m "feat: add sqlite state store and runtime lock"
```

## Task 4: Implement Command Envelope Parsing And Validation

**Files:**
- Create: `/home/zhaochen/mail.codex/src/mail_controller/parser.py`
- Create: `/home/zhaochen/mail.codex/tests/fixtures/mail/valid_status.eml`
- Create: `/home/zhaochen/mail.codex/tests/fixtures/mail/quoted_old_command.eml`
- Create: `/home/zhaochen/mail.codex/tests/test_parser.py`
- Test: `/home/zhaochen/mail.codex/tests/test_parser.py`

- [ ] **Step 1: Write failing parser tests for the `[codex-command]` envelope**

```python
from pathlib import Path

import pytest

from mail_controller.parser import ParseError, parse_email_command


def test_parse_valid_top_level_command_block():
    payload = Path("tests/fixtures/mail/valid_status.eml").read_text()
    parsed = parse_email_command(
        payload,
        sender="ops@example.com",
        subject="status [codex]",
        allowlisted_senders={"ops@example.com"},
        subject_prefix="[codex]",
        shared_secret="s3cr3t",
    )
    assert parsed.command == "status"
    assert parsed.request_id == "req-100"


def test_reject_invalid_subject_prefix():
    payload = Path("tests/fixtures/mail/valid_status.eml").read_text()
    with pytest.raises(ParseError):
        parse_email_command(
            payload,
            sender="ops@example.com",
            subject="status",
            allowlisted_senders={"ops@example.com"},
            subject_prefix="[codex]",
            shared_secret="s3cr3t",
        )


def test_reject_quoted_old_command_block():
    payload = Path("tests/fixtures/mail/quoted_old_command.eml").read_text()
    with pytest.raises(ParseError):
        parse_email_command(
            payload,
            sender="ops@example.com",
            subject="status [codex]",
            allowlisted_senders={"ops@example.com"},
            subject_prefix="[codex]",
            shared_secret="s3cr3t",
        )


def test_reject_unknown_extra_fields():
    payload = "[codex-command]\\nrequest-id: req-101\\ncmd: status\\nfoo: bar\\ntoken: s3cr3t\\n[/codex-command]"
    with pytest.raises(ParseError):
        parse_email_command(
            payload,
            sender="ops@example.com",
            subject="status [codex]",
            allowlisted_senders={"ops@example.com"},
            subject_prefix="[codex]",
            shared_secret="s3cr3t",
        )
```

- [ ] **Step 2: Run the parser tests to verify they fail**

Run:

```bash
.venv/bin/python -m pytest tests/test_parser.py -q
```

Expected: FAIL with missing parser.

- [ ] **Step 3: Implement envelope parsing, sender validation, and command rules**

```python
ENVELOPE_START = "[codex-command]"
ENVELOPE_END = "[/codex-command]"


def parse_email_command(raw_text: str, sender: str, subject: str, allowlisted_senders: set[str], subject_prefix: str, shared_secret: str) -> ParsedCommand:
    if sender not in allowlisted_senders:
        raise ParseError("sender not allowed")
    if subject_prefix not in subject:
        raise ParseError("missing subject prefix")
    first_block = extract_first_nonempty_plaintext_block(raw_text)
    if not first_block.startswith(ENVELOPE_START):
        raise ParseError("missing command envelope")
    fields = parse_key_value_block(first_block)
    if fields["token"] != shared_secret:
        raise ParseError("invalid token")
    reject_unknown_fields(fields, allowed={"request-id", "cmd", "task", "cwd", "session", "token", "prompt"})
    return validate_command_fields(fields)
```

- [ ] **Step 4: Run the parser tests to verify they pass**

Run:

```bash
.venv/bin/python -m pytest tests/test_parser.py -q
```

Expected: PASS

- [ ] **Step 5: Commit the command parser**

```bash
git add src/mail_controller/parser.py tests/fixtures/mail/valid_status.eml tests/fixtures/mail/quoted_old_command.eml tests/test_parser.py
git commit -m "feat: add command envelope parser"
```

## Task 5: Implement Bootstrap Skill Enforcement And Context Files

**Files:**
- Create: `/home/zhaochen/mail.codex/src/mail_controller/bootstrap.py`
- Create: `/home/zhaochen/mail.codex/src/mail_controller/context.py`
- Create: `/home/zhaochen/mail.codex/skills/mail-controller-execution/SKILL.md`
- Create: `/home/zhaochen/mail.codex/scripts/install_skill.sh`
- Create: `/home/zhaochen/mail.codex/tests/test_bootstrap.py`
- Create: `/home/zhaochen/mail.codex/tests/test_context.py`
- Test: `/home/zhaochen/mail.codex/tests/test_bootstrap.py`
- Test: `/home/zhaochen/mail.codex/tests/test_context.py`

- [ ] **Step 1: Write failing tests for skill preflight and context-file generation**

```python
import json
from pathlib import Path

from mail_controller.bootstrap import build_bootstrap_prompt, verify_skill_installed
from mail_controller.context import write_execution_context


def test_bootstrap_prompt_requires_named_skill(tmp_path: Path):
    prompt = build_bootstrap_prompt(
        skill_name="mail-controller-execution",
        execution_context_path=tmp_path / "execution_context.json",
        task_context_path=tmp_path / "task_context.md",
        checkpoint_path=tmp_path / "checkpoint.md",
    )
    assert "mail-controller-execution" in prompt
    assert "execution_context.json" in prompt


def test_verify_skill_contract_rejects_empty_skill(tmp_path: Path):
    skill_dir = tmp_path / "mail-controller-execution"
    skill_dir.mkdir()
    (skill_dir / "SKILL.md").write_text("# empty")
    with pytest.raises(RuntimeError):
        verify_skill_installed(tmp_path, "mail-controller-execution")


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
    assert {"command", "task", "session", "cwd", "mode", "risk_flags", "report_schema_path"} <= set(payload)
```

- [ ] **Step 2: Run the bootstrap/context tests to verify they fail**

Run:

```bash
.venv/bin/python -m pytest tests/test_bootstrap.py tests/test_context.py -q
```

Expected: FAIL with missing modules.

- [ ] **Step 3: Implement skill source, installer, preflight, and context writers**

```python
def verify_skill_installed(skill_dir: Path, skill_name: str) -> Path:
    skill_path = skill_dir / skill_name / "SKILL.md"
    if not skill_path.exists():
        raise RuntimeError(f"required skill missing: {skill_name}")
    content = skill_path.read_text()
    required_markers = ["checkpoint", "final JSON report", "execution_context.json", "task_context.md"]
    if any(marker not in content for marker in required_markers):
        raise RuntimeError(f"invalid skill contract: {skill_name}")
    return skill_path


def build_bootstrap_prompt(skill_name: str, execution_context_path: Path, task_context_path: Path, checkpoint_path: Path) -> str:
    return (
        f"Use skill {skill_name}. "
        f"Read {execution_context_path}, {task_context_path}, and {checkpoint_path} before acting. "
        "Acknowledge bootstrap_skill_loaded=true in the final JSON report."
    )
```

```bash
#!/usr/bin/env bash
set -euo pipefail
TARGET_DIR="${CODEX_HOME:-$HOME/.codex}/skills/mail-controller-execution"
mkdir -p "$TARGET_DIR"
cp skills/mail-controller-execution/SKILL.md "$TARGET_DIR/SKILL.md"
```

- [ ] **Step 4: Run the bootstrap/context tests to verify they pass**

Run:

```bash
.venv/bin/python -m pytest tests/test_bootstrap.py tests/test_context.py -q
```

Expected: PASS

- [ ] **Step 5: Commit skill enforcement and context generation**

```bash
git add src/mail_controller/bootstrap.py src/mail_controller/context.py skills/mail-controller-execution/SKILL.md scripts/install_skill.sh tests/test_bootstrap.py tests/test_context.py
git commit -m "feat: add bootstrap skill enforcement"
```

## Task 6: Implement Report Parsing And CLI Runner

**Files:**
- Create: `/home/zhaochen/mail.codex/src/mail_controller/reporting.py`
- Create: `/home/zhaochen/mail.codex/src/mail_controller/runner.py`
- Create: `/home/zhaochen/mail.codex/tests/scripts/fake_codex_jsonl.py`
- Create: `/home/zhaochen/mail.codex/tests/scripts/long_running_child.py`
- Create: `/home/zhaochen/mail.codex/tests/test_reporting.py`
- Create: `/home/zhaochen/mail.codex/tests/test_runner.py`
- Test: `/home/zhaochen/mail.codex/tests/test_reporting.py`
- Test: `/home/zhaochen/mail.codex/tests/test_runner.py`

- [ ] **Step 1: Write failing tests for final reports, fallback reports, and interrupt escalation**

```python
from pathlib import Path

from mail_controller.reporting import build_fallback_report, parse_final_report
from mail_controller.runner import CodexRunner


def test_parse_final_report_accepts_valid_json(tmp_path: Path):
    report_path = tmp_path / "last_message.json"
    report_path.write_text('{"execution_status":"completed","report_source":"codex_final","bootstrap_skill_loaded":true,"summary":"ok","current_task":"task-a","current_session":"session-a","cwd":"/tmp","last_known_action":"done","artifacts_or_changes":[],"next_recommended_action":[],"needs_attention":false}')
    report = parse_final_report(report_path)
    assert report.execution_status == "completed"


def test_build_fallback_report_uses_controller_source():
    report = build_fallback_report(
        execution_status="interrupted",
        current_task="task-a",
        current_session="session-a",
        cwd="/tmp",
        last_known_action="running tests",
    )
    assert report.report_source == "controller_fallback"


def test_resume_report_is_post_validated_and_falls_back_when_invalid(tmp_path: Path):
    report_path = tmp_path / "last_message.json"
    report_path.write_text('not valid json')
    (tmp_path / "checkpoint.md").write_text("phase: tests complete")
    report = final_or_fallback(
        execution=FakeExecution(task_name="task-a", session_id="session-a", cwd="/tmp"),
        outcome=FakeOutcome(exit_reason="completed"),
        last_message_path=str(report_path),
    )
    assert report.report_source == "controller_fallback"
    assert "tests complete" in report.last_known_action


def test_runner_builds_codex_argv_with_required_output_flags(tmp_path: Path):
    runner = CodexRunner(codex_bin="codex", work_root=tmp_path)
    argv = runner.build_run_argv(prompt="do work", schema_path=tmp_path / "schema.json", output_path=tmp_path / "report.json")
    assert "--json" in argv
    assert "--output-last-message" in argv
    assert "--output-schema" in argv


def test_runner_extracts_codex_thread_id_from_start_output(tmp_path: Path):
    runner = CodexRunner(codex_bin="python", work_root=tmp_path)
    result = runner.parse_start_result('{"thread_id":"thread-123"}')
    assert result.codex_thread_id == "thread-123"


def test_resume_uses_output_last_message_without_output_schema(tmp_path: Path):
    runner = CodexRunner(codex_bin="codex", work_root=tmp_path)
    argv = runner.build_resume_argv(session_id="thread-123", prompt="continue", output_path=tmp_path / "report.json")
    assert "--output-last-message" in argv
    assert "--output-schema" not in argv


def test_interrupt_escalates_to_force_kill_when_child_ignores_sigint(tmp_path: Path):
    runner = CodexRunner(codex_bin="python", work_root=tmp_path)
    handle = runner.start_fake_long_running(["tests/scripts/long_running_child.py"])
    outcome = runner.interrupt(handle, grace_seconds=0.1, hard_stop_seconds=0.1)
    assert outcome.exit_reason == "force_killed"
```

- [ ] **Step 2: Run the reporting/runner tests to verify they fail**

Run:

```bash
.venv/bin/python -m pytest tests/test_reporting.py tests/test_runner.py -q
```

Expected: FAIL with missing runner/reporting code.

- [ ] **Step 3: Implement final-report parsing, fallback reporting, runner start/resume, and process-group interrupts**

```python
process = subprocess.Popen(
    argv,
    cwd=str(cwd),
    stdout=subprocess.PIPE,
    stderr=subprocess.PIPE,
    text=True,
    start_new_session=True,
)
```

```python
def parse_start_result(self, json_line: str) -> RunnerStartResult:
    payload = json.loads(json_line)
    return RunnerStartResult(started=True, codex_thread_id=payload["thread_id"])


def interrupt(self, handle: RunnerHandle, grace_seconds: float, hard_stop_seconds: float) -> InterruptOutcome:
    os.killpg(handle.process_group_id, signal.SIGINT)
    if self._wait_dead(handle, grace_seconds):
        return InterruptOutcome(exit_reason="interrupted")
    os.killpg(handle.process_group_id, signal.SIGTERM)
    if self._wait_dead(handle, hard_stop_seconds):
        return InterruptOutcome(exit_reason="force_killed")
    os.killpg(handle.process_group_id, signal.SIGKILL)
    if self._wait_dead(handle, hard_stop_seconds):
        return InterruptOutcome(exit_reason="force_killed")
    return InterruptOutcome(exit_reason="lost")


def build_resume_argv(self, session_id: str, prompt: str, output_path: Path) -> list[str]:
    # codex exec resume in cli 0.111.0 does not expose --output-schema, so resume/query
    # use bootstrap-prompt JSON requirements plus post-run validation of output_last_message.
    return [
        self.codex_bin,
        "exec",
        "resume",
        session_id,
        prompt,
        "--json",
        "--output-last-message",
        str(output_path),
    ]
```

- [ ] **Step 4: Run the reporting/runner tests to verify they pass**

Run:

```bash
.venv/bin/python -m pytest tests/test_reporting.py tests/test_runner.py -q
```

Expected: PASS

- [ ] **Step 5: Commit reporting and runner**

```bash
git add src/mail_controller/reporting.py src/mail_controller/runner.py tests/scripts/fake_codex_jsonl.py tests/scripts/long_running_child.py tests/test_reporting.py tests/test_runner.py
git commit -m "feat: add codex cli runner and reports"
```

## Task 7: Implement Controller Resolution And State Machine

**Files:**
- Create: `/home/zhaochen/mail.codex/src/mail_controller/controller.py`
- Create: `/home/zhaochen/mail.codex/tests/fakes.py`
- Create: `/home/zhaochen/mail.codex/tests/test_controller.py`
- Test: `/home/zhaochen/mail.codex/tests/test_controller.py`

- [ ] **Step 1: Write failing controller tests for busy rejection, force handoff, recovery, and target resolution**

```python
from mail_controller.controller import Controller, ControllerBusyError
from tests.fakes import FakeRunner, make_store


def test_run_rejects_session_and_always_creates_new_session(tmp_path):
    store = make_store(tmp_path)
    controller = Controller(store=store, runner=FakeRunner())
    with pytest.raises(ValueError):
        controller.handle({"cmd": "run", "task": "task-a", "cwd": "/tmp/task-a", "session": "session-a", "prompt": "do work"})


def test_run_resolves_cwd_without_mutating_existing_task(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    controller = Controller(store=store, runner=FakeRunner())
    controller.handle({"cmd": "run", "task": "task-a", "prompt": "do work"})
    assert store.get_task("task-a").cwd == "/tmp/task-a"
    controller.handle({"cmd": "run", "task": "task-a", "cwd": "/tmp/override", "prompt": "do work"})
    assert store.get_task("task-a").cwd == "/tmp/task-a"


def test_run_creates_new_task_only_when_task_and_cwd_are_both_supplied(tmp_path):
    store = make_store(tmp_path)
    controller = Controller(store=store, runner=FakeRunner())
    with pytest.raises(ValueError):
        controller.handle({"cmd": "run", "task": "new-task", "prompt": "do work"})
    controller.handle({"cmd": "run", "task": "new-task", "cwd": "/tmp/new-task", "prompt": "do work"})
    assert store.get_task("new-task").cwd == "/tmp/new-task"


def test_busy_gate_rejects_resume_query_and_switch(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    store.create_session("session-a", "task-a", "/tmp/task-a")
    store.set_lock_state(active_execution_id="exec-1", lock_state="running")
    controller = Controller(store=store, runner=FakeRunner())
    with pytest.raises(ControllerBusyError):
        controller.handle({"cmd": "resume", "session": "session-a", "prompt": "continue"})
    with pytest.raises(ControllerBusyError):
        controller.handle({"cmd": "query", "session": "session-a", "prompt": "status?"})
    with pytest.raises(ControllerBusyError):
        controller.handle({"cmd": "switch", "task": "task-a", "cwd": "/tmp/other"})


def test_status_and_listing_commands_do_not_require_idle_lock(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    store.create_session("session-a", "task-a", "/tmp/task-a")
    store.set_lock_state(active_execution_id="exec-1", lock_state="running")
    controller = Controller(store=store, runner=FakeRunner())
    assert controller.handle({"cmd": "status"})["lock_state"] == "running"
    assert len(controller.handle({"cmd": "list-sessions"})["sessions"]) == 1


def test_resume_without_session_uses_latest_session_of_current_task(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    store.create_session("session-a", "task-a", "/tmp/task-a")
    controller = Controller(store=store, runner=FakeRunner())
    resolved = controller.resolve_followup_target({"cmd": "resume", "task": "task-a"})
    assert resolved.session_id == "session-a"


def test_resume_rejects_explicit_cwd_and_mismatched_task_session(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    store.create_task("task-b", "/tmp/task-b")
    store.create_session("session-a", "task-a", "/tmp/task-a")
    controller = Controller(store=store, runner=FakeRunner())
    with pytest.raises(ValueError):
        controller.handle({"cmd": "resume", "session": "session-a", "cwd": "/tmp/other", "prompt": "continue"})
    with pytest.raises(ValueError):
        controller.handle({"cmd": "resume", "session": "session-a", "task": "task-b", "prompt": "continue"})


def test_query_targets_existing_session_without_creating_new_session(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    store.create_session("session-a", "task-a", "/tmp/task-a")
    runner = FakeRunner()
    controller = Controller(store=store, runner=runner)
    controller.handle({"cmd": "query", "task": "task-a", "prompt": "status?"})
    assert runner.resume_calls == 1
    assert store.count_sessions() == 1
    assert store.get_task("task-a").latest_session_id == "session-a"


def test_run_is_rejected_while_busy_without_force(tmp_path):
    store = make_store(tmp_path)
    store.set_lock_state(active_execution_id="exec-1", lock_state="running")
    controller = Controller(store=store, runner=FakeRunner())
    with pytest.raises(ControllerBusyError):
        controller.handle({"cmd": "run", "task": "task-a", "cwd": "/tmp/task-a", "prompt": "do work"})


def test_switch_updates_task_cwd_only_when_idle(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/old")
    controller = Controller(store=store, runner=FakeRunner())
    controller.handle({"cmd": "switch", "task": "task-a", "cwd": "/tmp/new"})
    assert store.get_task("task-a").cwd == "/tmp/new"


def test_switch_creates_new_task_when_task_and_cwd_are_supplied(tmp_path):
    store = make_store(tmp_path)
    controller = Controller(store=store, runner=FakeRunner())
    controller.handle({"cmd": "switch", "task": "task-b", "cwd": "/tmp/task-b"})
    assert store.get_task("task-b").cwd == "/tmp/task-b"


def test_archive_session_requires_explicit_session(tmp_path):
    store = make_store(tmp_path)
    controller = Controller(store=store, runner=FakeRunner())
    with pytest.raises(ValueError):
        controller.handle({"cmd": "archive-session"})


def test_archive_session_rejects_while_busy_and_default_lists_hide_archived(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    store.create_session("session-a", "task-a", "/tmp/task-a")
    store.create_session("session-b", "task-a", "/tmp/task-a")
    store.set_lock_state(active_execution_id="exec-1", active_session_id="session-a", lock_state="running")
    controller = Controller(store=store, runner=FakeRunner())
    with pytest.raises(ControllerBusyError):
        controller.handle({"cmd": "archive-session", "session": "session-b"})
    store.clear_lock()
    controller.handle({"cmd": "archive-session", "session": "session-b"})
    sessions = controller.handle({"cmd": "list-sessions"})["sessions"]
    assert "session-b" not in [session["session_id"] for session in sessions]


def test_resume_unarchives_archived_session(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    store.create_session("session-a", "task-a", "/tmp/task-a", archived=True)
    controller = Controller(store=store, runner=FakeRunner())
    controller.handle({"cmd": "resume", "session": "session-a", "prompt": "continue"})
    assert store.get_session("session-a").archived is False
    assert store.get_task("task-a").latest_session_id == "session-a"


def test_force_run_interrupts_then_starts_new_execution(tmp_path):
    store = make_store(tmp_path)
    store.set_lock_state(active_execution_id="exec-1", lock_state="running")
    runner = FakeRunner()
    controller = Controller(store=store, runner=runner)
    controller.handle({"cmd": "force-run", "task": "task-a", "cwd": "/tmp/task-a", "prompt": "replace"})
    assert runner.interrupt_calls == 1
    assert runner.start_calls == 1


def test_recover_clears_lost_lock_when_process_is_gone(tmp_path):
    store = make_store(tmp_path)
    runner = FakeRunner(process_is_alive=False)
    store.set_lock_state(active_execution_id="exec-1", lock_state="lost")
    controller = Controller(store=store, runner=runner)
    controller.handle({"cmd": "recover"})
    assert store.get_runtime_lock().lock_state == "idle"
    assert store.execution_reports_for("exec-1")


def test_automatic_stale_lock_reconciliation_clears_dead_running_lock(tmp_path):
    store = make_store(tmp_path)
    store.set_lock_state(active_execution_id="exec-1", lock_state="running")
    runner = FakeRunner(process_is_alive=False)
    controller = Controller(store=store, runner=runner)
    controller.handle({"cmd": "run", "task": "task-a", "cwd": "/tmp/task-a", "prompt": "retry"})
    assert store.get_runtime_lock().lock_state == "running"


def test_recover_clears_lost_lock_when_process_can_be_killed(tmp_path):
    store = make_store(tmp_path)
    runner = FakeRunner(process_is_alive=True, kill_succeeds=True)
    store.set_lock_state(active_execution_id="exec-1", lock_state="lost")
    controller = Controller(store=store, runner=runner)
    controller.handle({"cmd": "recover"})
    assert store.get_runtime_lock().lock_state == "idle"
    assert store.execution_reports_for("exec-1")


def test_failed_reconciliation_returns_recovery_required(tmp_path):
    store = make_store(tmp_path)
    runner = FakeRunner(process_is_alive=True, kill_succeeds=False)
    store.set_lock_state(active_execution_id="exec-1", lock_state="lost")
    controller = Controller(store=store, runner=runner)
    with pytest.raises(RuntimeError, match="recovery_required"):
        controller.handle({"cmd": "run", "task": "task-a", "cwd": "/tmp/task-a", "prompt": "retry"})


def test_force_resume_clears_handoff_if_successor_never_starts(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    store.create_session("session-a", "task-a", "/tmp/task-a")
    store.set_lock_state(active_execution_id="exec-1", lock_state="running")
    runner = FakeRunner(start_succeeds=False)
    controller = Controller(store=store, runner=runner)
    with pytest.raises(RuntimeError):
        controller.handle({"cmd": "force-resume", "session": "session-a", "prompt": "continue"})
    assert store.get_runtime_lock().lock_state == "idle"


def test_force_resume_uses_latest_session_when_only_task_is_supplied(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    store.create_session("session-a", "task-a", "/tmp/task-a")
    runner = FakeRunner()
    controller = Controller(store=store, runner=runner)
    controller.handle({"cmd": "force-resume", "task": "task-a", "prompt": "continue"})
    assert runner.resume_calls == 1


def test_force_run_persists_interrupted_report_before_successor_ownership(tmp_path):
    store = make_store(tmp_path)
    store.set_lock_state(active_execution_id="exec-1", lock_state="running")
    runner = FakeRunner()
    controller = Controller(store=store, runner=runner)
    controller.handle({"cmd": "force-run", "task": "task-a", "cwd": "/tmp/task-a", "prompt": "replace"})
    assert store.execution_reports_for("exec-1")
    assert store.lock_history() == ["interrupting", "handoff", "running"]


def test_run_binds_runner_thread_id_to_session(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    runner = FakeRunner(started_thread_id="thread-123")
    controller = Controller(store=store, runner=runner)
    result = controller.handle({"cmd": "run", "task": "task-a", "prompt": "do work"})
    session = store.get_session(result.session_id)
    assert session.codex_thread_id == "thread-123"


def test_resume_requires_bootstrap_skill_preflight(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    store.create_session("session-a", "task-a", "/tmp/task-a")
    runner = FakeRunner()
    bootstrap = FakeBootstrap(skill_missing=True)
    controller = Controller(store=store, runner=runner, bootstrap=bootstrap)
    with pytest.raises(RuntimeError):
        controller.handle({"cmd": "resume", "session": "session-a", "prompt": "continue"})
    assert runner.resume_calls == 0


def test_start_failure_persists_failed_execution_report_and_clears_lock(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    runner = FakeRunner(start_raises=True)
    controller = Controller(store=store, runner=runner)
    with pytest.raises(RuntimeError):
        controller.handle({"cmd": "run", "task": "task-a", "prompt": "do work"})
    assert store.get_runtime_lock().lock_state == "idle"
    assert store.latest_execution_report()["report_source"] == "controller_fallback"


def test_unknown_lock_state_fails_closed(tmp_path):
    store = make_store(tmp_path)
    runner = FakeRunner()
    store.set_lock_state(active_execution_id="exec-1", lock_state="mystery")
    controller = Controller(store=store, runner=runner)
    with pytest.raises(RuntimeError, match="recovery_required"):
        controller.handle({"cmd": "run", "task": "task-a", "cwd": "/tmp/task-a", "prompt": "retry"})


def test_duplicate_sender_request_id_does_not_start_second_execution(tmp_path):
    store = make_store(tmp_path)
    store.create_task("task-a", "/tmp/task-a")
    runner = FakeRunner()
    controller = Controller(store=store, runner=runner)
    envelope = {"source_type": "mail", "sender": "ops@example.com", "request_id": "req-500", "message_id": "msg-1"}
    controller.handle_inbound(envelope, {"cmd": "run", "task": "task-a", "prompt": "do work"})
    controller.handle_inbound(envelope, {"cmd": "run", "task": "task-a", "prompt": "do work"})
    assert runner.start_calls == 1


def test_interrupt_lost_marks_lock_lost_and_persists_fallback_report(tmp_path):
    store = make_store(tmp_path)
    runner = FakeRunner(interrupt_exit_reason="lost")
    store.set_lock_state(active_execution_id="exec-1", lock_state="running")
    controller = Controller(store=store, runner=runner)
    with pytest.raises(RuntimeError, match="recovery_required"):
        controller.handle({"cmd": "interrupt"})
    assert store.get_runtime_lock().lock_state == "lost"
    assert store.execution_reports_for("exec-1")


def test_interrupt_success_returns_report_and_releases_lock(tmp_path):
    store = make_store(tmp_path)
    runner = FakeRunner(interrupt_exit_reason="interrupted")
    store.set_lock_state(active_execution_id="exec-1", lock_state="running")
    controller = Controller(store=store, runner=runner)
    result = controller.handle({"cmd": "interrupt"})
    assert "final_report" in result
    assert store.get_runtime_lock().lock_state == "idle"


def test_duplicate_request_returns_cached_rejection_without_replaying(tmp_path):
    store = make_store(tmp_path)
    runner = FakeRunner()
    controller = Controller(store=store, runner=runner)
    envelope = {"source_type": "mail", "sender": "ops@example.com", "request_id": "req-501", "message_id": "msg-1"}
    with pytest.raises(ValueError):
        controller.handle_inbound(envelope, {"cmd": "run", "task": "new-task", "prompt": "do work"})
    result = controller.handle_inbound(envelope, {"cmd": "run", "task": "new-task", "prompt": "do work"})
    assert result["status"] == "rejected"
    assert runner.start_calls == 0
```

- [ ] **Step 2: Run the controller tests to verify they fail**

Run:

```bash
.venv/bin/python -m pytest tests/test_controller.py -q
```

Expected: FAIL with missing controller implementation.

- [ ] **Step 3: Implement controller command dispatch and transactional lock transitions**

```python
def _require_idle_or_recoverable(self, parsed_command):
    if parsed_command.command in {"status", "list-sessions", "list-tasks", "recover"}:
        return
    self._reconcile_stale_lock()
    lock = self.store.get_runtime_lock()
    if lock.lock_state == "lost":
        raise RuntimeError("recovery_required")
    if lock.lock_state in {"running", "interrupting", "handoff"} and parsed_command.command in {"run", "resume", "query", "switch", "archive-session"}:
        raise ControllerBusyError("busy")
    if lock.lock_state not in {"idle", "running", "interrupting", "handoff", "lost"}:
        raise RuntimeError("recovery_required")


def _resolve_run_target(self, parsed_command):
    if parsed_command.task_name:
        task = self.store.find_task(parsed_command.task_name)
        if task is None:
            if not parsed_command.cwd:
                raise ValueError("new task requires both task and cwd")
            return self.store.create_task(parsed_command.task_name, parsed_command.cwd), parsed_command.cwd
        resolved_cwd = parsed_command.cwd or task.cwd
        return task, resolved_cwd
    current_task = self.store.get_current_task()
    if current_task is None:
        raise ValueError("run requires task or current task")
    resolved_cwd = parsed_command.cwd or current_task.cwd
    return current_task, resolved_cwd


def _switch_defaults(self, parsed_command):
    if not parsed_command.task_name and not parsed_command.cwd:
        raise ValueError("switch requires task, cwd, or both")
    if parsed_command.task_name and parsed_command.cwd:
        task = self.store.find_task(parsed_command.task_name)
        if task is None:
            task = self.store.create_task(parsed_command.task_name, parsed_command.cwd)
        else:
            self.store.update_task_cwd(task.name, parsed_command.cwd)
        self.store.set_current_task(task.name)
        return {"task": task.name, "cwd": parsed_command.cwd}
    if parsed_command.task_name:
        self.store.set_current_task(parsed_command.task_name)
        return {"task": parsed_command.task_name, "cwd": self.store.get_task(parsed_command.task_name).cwd}
    current_task = self.store.get_current_task()
    if current_task is None:
        raise ValueError("cwd-only switch requires an existing current task")
    self.store.update_task_cwd(current_task.name, parsed_command.cwd)
    return {"task": current_task.name, "cwd": parsed_command.cwd}


def handle(self, parsed_command):
    self._require_idle_or_recoverable(parsed_command)
    if parsed_command.command == "status":
        return self._status()
    if parsed_command.command == "list-sessions":
        return self._list_sessions()
    if parsed_command.command == "list-tasks":
        return self._list_tasks()
    if parsed_command.command == "switch":
        return self._switch_defaults(parsed_command)
    if parsed_command.command == "run":
        return self._start_run(parsed_command)
    if parsed_command.command == "resume":
        return self._handle_resume(parsed_command)
    if parsed_command.command == "archive-session":
        return self._archive_session(parsed_command)
    if parsed_command.command == "interrupt":
        return self._interrupt_active_if_needed()
    if parsed_command.command == "force-run":
        return self._handle_force_run(parsed_command)
    if parsed_command.command == "force-resume":
        return self._handle_force_resume(parsed_command)
    if parsed_command.command == "recover":
        return self._handle_recover()
    if parsed_command.command == "query":
        return self._handle_query(parsed_command)
    raise ControllerError(f"unsupported command: {parsed_command.command}")


def handle_inbound(self, envelope, parsed_command):
    command = self.store.record_command(
        source_type=envelope["source_type"],
        sender=envelope["sender"],
        request_id=envelope["request_id"],
        message_id=envelope["message_id"],
        parsed_command=parsed_command,
    )
    if command.status in {"succeeded", "failed", "rejected"}:
        return self.store.get_command_result(command.command_id)
    try:
        result = self.handle(parsed_command)
    except Exception as exc:
        result = {"status": "rejected", "error": str(exc)}
        self.store.mark_command_finished(command.command_id, status="rejected", result_summary=result, decision_reason=str(exc))
        raise
    self.store.mark_command_finished(command.command_id, status="succeeded", result_summary=result)
    return result


def resolve_followup_target(self, parsed_command):
    if parsed_command.command in {"resume", "query", "force-resume"} and parsed_command.cwd:
        raise ValueError("explicit cwd is not allowed for follow-up commands")
    if parsed_command.command == "run" and parsed_command.session_id:
        raise ValueError("run cannot accept session")
    if parsed_command.session_id:
        session = self.store.get_session(parsed_command.session_id)
        if parsed_command.task_name and session.task_name != parsed_command.task_name:
            raise ValueError("session/task mismatch")
        return session
    if parsed_command.task_name:
        task = self.store.get_task(parsed_command.task_name)
        if task.latest_session_id:
            return self.store.get_session(task.latest_session_id)
    current_task = self.store.get_current_task()
    if current_task and current_task.latest_session_id:
        return self.store.get_session(current_task.latest_session_id)
    raise ControllerError("no session available")
```

```python
def handle_force_resume(self, parsed_command):
    self._reconcile_stale_lock()
    interrupted = self._interrupt_active_if_needed(for_handoff=True)
    try:
        session = self.resolve_followup_target({**parsed_command, "command": "force-resume"})
        self.store.unarchive_session(session.session_id)
        self.store.set_lock_state(active_execution_id=interrupted["execution_id"] if interrupted else None, lock_state="handoff")
        successor = self._resume_existing_session(session, parsed_command, update_current=True, ownership_mode="handoff")
        if not successor.started:
            self.store.clear_lock()
            raise RuntimeError("successor_start_failed")
        self.store.transfer_lock_to(successor.execution_id, lock_state="running")
        return successor
    except Exception:
        self.store.clear_lock()
        raise


def _handle_force_run(self, parsed_command):
    self._reconcile_stale_lock()
    interrupted = self._interrupt_active_if_needed(for_handoff=True)
    try:
        task, resolved_cwd = self._resolve_run_target(parsed_command)
        session = self.store.create_new_session_for_run(task_name=task.name, cwd=resolved_cwd)
        self.store.set_lock_state(active_execution_id=interrupted["execution_id"] if interrupted else None, lock_state="handoff")
        successor = self._start_execution_for_session(session, parsed_command, ownership_mode="handoff")
        if not successor.started:
            self.store.clear_lock()
            raise RuntimeError("successor_start_failed")
        self.store.transfer_lock_to(successor.execution_id, lock_state="running")
        return successor
    except Exception:
        self.store.clear_lock()
        raise


def _start_run(self, parsed_command):
    task, resolved_cwd = self._resolve_run_target(parsed_command)
    session = self.store.create_new_session_for_run(task_name=task.name, cwd=resolved_cwd)
    return self._start_execution_for_session(session, parsed_command, ownership_mode="standard")


def _handle_resume(self, parsed_command):
    session = self.resolve_followup_target(parsed_command)
    self.store.unarchive_session(session.session_id)
    return self._resume_existing_session(session, parsed_command, update_current=True, ownership_mode="standard")


def _handle_query(self, parsed_command):
    session = self.resolve_followup_target(parsed_command)
    return self._resume_existing_session(session, parsed_command, update_current=False, ownership_mode="standard")


def _handle_recover(self):
    execution = self.store.get_active_execution()
    if execution is None:
        self.store.clear_lock()
        return {"lock_state": "idle"}
    if not self.runner.process_is_alive(execution):
        report = self.reporting.build_recovery_report(execution, reason="process_missing")
        self.store.finish_execution(execution.execution_id, {"exit_reason": "recovered"})
        self.store.attach_report(execution.execution_id, report)
        self.store.clear_lock()
        return {"lock_state": "idle", "recovered": True, "final_report": report}
    if self.runner.kill_orphan(execution):
        report = self.reporting.build_recovery_report(execution, reason="process_killed")
        self.store.finish_execution(execution.execution_id, {"exit_reason": "recovered"})
        self.store.attach_report(execution.execution_id, report)
        self.store.clear_lock()
        return {"lock_state": "idle", "recovered": True, "final_report": report}
    raise RuntimeError("recovery_required")


def _reconcile_stale_lock(self):
    execution = self.store.get_active_execution()
    if execution is None:
        return
    lock = self.store.get_runtime_lock()
    if lock.lock_state == "lost":
        raise RuntimeError("recovery_required")
    if lock.lock_state == "running" and not self.runner.process_is_alive(execution):
        report = self.reporting.build_recovery_report(execution, reason="stale_running_lock")
        self.store.finish_execution(execution.execution_id, {"exit_reason": "recovered"})
        self.store.attach_report(execution.execution_id, report)
        self.store.clear_lock()


def _interrupt_active_if_needed(self, for_handoff: bool = False):
    execution = self.store.get_active_execution()
    if execution is None:
        return None
    self.store.set_lock_state(active_execution_id=execution.execution_id, lock_state="interrupting")
    outcome = self.runner.interrupt(execution, self.config.interrupt_grace_seconds, self.config.interrupt_hard_stop_seconds)
    if outcome.exit_reason == "lost":
        report = self.reporting.build_fallback_report(
            execution_status="lost",
            current_task=execution.task_name,
            current_session=execution.session_id,
            cwd=execution.cwd,
            last_known_action="interrupt failed",
        )
        self.store.finish_execution(execution.execution_id, outcome)
        self.store.attach_report(execution.execution_id, report)
        self.store.set_lock_state(active_execution_id=execution.execution_id, lock_state="lost")
        raise RuntimeError("recovery_required")
    report = self.reporting.final_or_fallback(
        execution=execution,
        outcome=outcome,
        last_message_path=execution.last_message_path,
    )
    self.store.finish_execution(execution.execution_id, outcome)
    self.store.attach_report(execution.execution_id, report)
    if not for_handoff:
        self.store.clear_lock()
        return {"execution_id": execution.execution_id, "final_report": report}
    return {"execution_id": execution.execution_id, "final_report": report}


def _start_execution_for_session(self, session, parsed_command, ownership_mode: str):
    skill_path = self.bootstrap.verify_skill_installed(self.config.codex_skill_dir, "mail-controller-execution")
    output_path = self.config.runtime_dir / session.session_id / "last_message.json"
    context_paths = self.context.write_execution_context(
        self.config.runtime_dir / session.session_id,
        {
            "command": parsed_command.command,
            "task": session.task_name,
            "session": session.session_id,
            "cwd": session.cwd,
            "mode": "controller-driven",
            "risk_flags": ["remote", "mail"],
            "report_schema_path": str(self.bootstrap.schema_path()),
        },
    )
    prompt = self.bootstrap.build_bootstrap_prompt(
        skill_name="mail-controller-execution",
        execution_context_path=context_paths.execution_context_path,
        task_context_path=context_paths.task_context_path,
        checkpoint_path=context_paths.checkpoint_path,
    ) + "\n\n" + parsed_command.prompt
    execution = self.store.create_execution(
        command_id=self.store.current_command_id(),
        session_id=session.session_id,
        last_message_path=str(output_path),
    )
    try:
        started = self.runner.start(
            execution=execution,
            session=session,
            prompt=prompt,
            schema_path=self.bootstrap.schema_path(),
            output_path=output_path,
        )
    except Exception as exc:
        report = self.reporting.build_fallback_report(
            execution_status="failed",
            current_task=session.task_name,
            current_session=session.session_id,
            cwd=session.cwd,
            last_known_action=f"runner start failed: {exc}",
        )
        self.store.finish_execution(execution.execution_id, {"exit_reason": "failed"})
        self.store.attach_report(execution.execution_id, report)
        self.store.clear_lock()
        raise
    if ownership_mode == "standard":
        self.store.set_lock_state(active_execution_id=execution.execution_id, lock_state="running")
    self.store.mark_session_current(session.session_id)
    self.store.bind_codex_thread_id(session.session_id, started.codex_thread_id)
    self.store.bind_process_identity(execution.execution_id, started.pid, started.process_group_id)
    return started


def _resume_existing_session(self, session, parsed_command, update_current: bool, ownership_mode: str):
    skill_path = self.bootstrap.verify_skill_installed(self.config.codex_skill_dir, "mail-controller-execution")
    output_path = self.config.runtime_dir / session.session_id / "last_message.json"
    context_paths = self.context.write_execution_context(
        self.config.runtime_dir / session.session_id,
        {
            "command": parsed_command.command,
            "task": session.task_name,
            "session": session.session_id,
            "cwd": session.cwd,
            "mode": "controller-driven",
            "risk_flags": ["remote", "mail", "follow-up"],
            "report_schema_path": str(self.bootstrap.schema_path()),
        },
    )
    prompt = self.bootstrap.build_bootstrap_prompt(
        skill_name="mail-controller-execution",
        execution_context_path=context_paths.execution_context_path,
        task_context_path=context_paths.task_context_path,
        checkpoint_path=context_paths.checkpoint_path,
    ) + "\n\n" + parsed_command.prompt
    execution = self.store.create_execution(
        command_id=self.store.current_command_id(),
        session_id=session.session_id,
        last_message_path=str(output_path),
    )
    try:
        started = self.runner.resume(
            execution=execution,
            session=session,
            prompt=prompt,
            output_path=output_path,
        )
    except Exception as exc:
        report = self.reporting.build_fallback_report(
            execution_status="failed",
            current_task=session.task_name,
            current_session=session.session_id,
            cwd=session.cwd,
            last_known_action=f"runner resume failed: {exc}",
        )
        self.store.finish_execution(execution.execution_id, {"exit_reason": "failed"})
        self.store.attach_report(execution.execution_id, report)
        self.store.clear_lock()
        raise
    if ownership_mode == "standard":
        self.store.set_lock_state(active_execution_id=execution.execution_id, lock_state="running")
    if update_current:
        self.store.mark_session_current(session.session_id)
    self.store.bind_process_identity(execution.execution_id, started.pid, started.process_group_id)
    return started
```

- [ ] **Step 4: Run the controller tests to verify they pass**

Run:

```bash
.venv/bin/python -m pytest tests/test_controller.py -q
```

Expected: PASS

- [ ] **Step 5: Commit controller orchestration**

```bash
git add src/mail_controller/controller.py tests/fakes.py tests/test_controller.py
git commit -m "feat: add controller state machine"
```

## Task 8: Implement IMAP/SMTP Email Adapter

**Files:**
- Create: `/home/zhaochen/mail.codex/src/mail_controller/email_adapter.py`
- Modify: `/home/zhaochen/mail.codex/tests/conftest.py`
- Create: `/home/zhaochen/mail.codex/tests/test_email_adapter.py`
- Test: `/home/zhaochen/mail.codex/tests/test_email_adapter.py`

- [ ] **Step 1: Write failing email-adapter tests for polling, parsing, and reply formatting**

```python
from mail_controller.email_adapter import EmailAdapter


def test_poll_once_returns_only_valid_command_messages(fake_imap, fake_smtp, config):
    adapter = EmailAdapter(config=config, imap_client=fake_imap, smtp_client=fake_smtp)
    messages = adapter.poll_once()
    assert [msg.request_id for msg in messages] == ["req-100"]


def test_poll_once_rejects_invalid_subject_and_sends_structured_reply(fake_imap, fake_smtp, config):
    adapter = EmailAdapter(config=config, imap_client=fake_imap, smtp_client=fake_smtp)
    adapter.poll_once()
    assert any("rejected" in message.get_content().lower() for message in fake_smtp.sent_messages)


def test_send_reply_preserves_request_id(fake_imap, fake_smtp, config):
    adapter = EmailAdapter(config=config, imap_client=fake_imap, smtp_client=fake_smtp)
    adapter.send_reply(to_address="ops@example.com", subject="[codex] status", body="ok", request_id="req-100")
    assert "req-100" in fake_smtp.sent_messages[0].get_content()
```

- [ ] **Step 2: Run the email-adapter tests to verify they fail**

Run:

```bash
.venv/bin/python -m pytest tests/test_email_adapter.py -q
```

Expected: FAIL with missing adapter implementation.

- [ ] **Step 3: Implement IMAP poll-once, message parsing, and SMTP replies**

```python
def poll_once(self) -> list[InboundMessage]:
    self.imap.select(self.config.imap_folder)
    _, data = self.imap.search(None, "UNSEEN")
    messages = []
    for uid in data[0].split():
        raw = self._fetch_rfc822(uid)
        try:
            parsed = self._parse_if_command(raw)
        except ParseError as exc:
            self.send_reply(
                to_address=self._extract_sender(raw),
                subject=f"{self.config.subject_prefix} rejected",
                body=f"rejected: {exc}",
                request_id=self._best_effort_request_id(raw),
            )
            continue
        messages.append(parsed)
    return messages
```

```python
@pytest.fixture
def fake_imap():
    return FakeImapClient.from_messages(
        valid_messages=["tests/fixtures/mail/valid_status.eml"],
        invalid_messages=["tests/fixtures/mail/quoted_old_command.eml"],
    )


@pytest.fixture
def fake_smtp():
    return FakeSmtpClient()


@pytest.fixture
def config(tmp_path):
    return build_test_config(tmp_path)
```

- [ ] **Step 4: Run the email-adapter tests to verify they pass**

Run:

```bash
.venv/bin/python -m pytest tests/test_email_adapter.py -q
```

Expected: PASS

- [ ] **Step 5: Commit the email adapter**

```bash
git add src/mail_controller/email_adapter.py tests/test_email_adapter.py
git commit -m "feat: add imap and smtp adapter"
```

## Task 9: Wire The Service Loop And Operational CLI

**Files:**
- Create: `/home/zhaochen/mail.codex/src/mail_controller/service.py`
- Modify: `/home/zhaochen/mail.codex/src/mail_controller/cli.py`
- Modify: `/home/zhaochen/mail.codex/tests/conftest.py`
- Create: `/home/zhaochen/mail.codex/tests/test_service_cli.py`
- Test: `/home/zhaochen/mail.codex/tests/test_service_cli.py`

- [ ] **Step 1: Write failing service/CLI tests for `poll-once`, `serve`, and `recover`**

```python
from mail_controller.cli import main


def test_poll_once_runs_without_looping(monkeypatch, tmp_path):
    exit_code = main(["poll-once"])
    assert exit_code == 0


def test_recover_command_invokes_controller_recovery(monkeypatch):
    calls = []
    monkeypatch.setattr("mail_controller.cli.run_recover", lambda: calls.append("recover") or 0)
    assert main(["recover"]) == 0
    assert calls == ["recover"]


def test_service_sends_terminal_report_reply(service_harness):
    service_harness.process_mail(
        """
        [codex-command]
        request-id: req-300
        cmd: run
        task: mail-controller
        cwd: /tmp/mail-controller
        token: s3cr3t
        prompt:
        start the task
        [/codex-command]
        """,
        sender="ops@example.com",
        subject="[codex] run",
    )
    service_harness.drain_running_executions()
    assert any("report_source" in message.get_content() for message in service_harness.smtp.sent_messages)


def test_service_sends_reject_reply_on_busy_or_recovery_required(service_harness):
    service_harness.controller.force_error = ControllerBusyError("busy")
    service_harness.process_mail(
        """
        [codex-command]
        request-id: req-301
        cmd: run
        task: mail-controller
        cwd: /tmp/mail-controller
        token: s3cr3t
        prompt:
        start the task
        [/codex-command]
        """,
        sender="ops@example.com",
        subject="[codex] run",
    )
    assert any("rejected" in message.get_content().lower() for message in service_harness.smtp.sent_messages)
```

- [ ] **Step 2: Run the service/CLI tests to verify they fail**

Run:

```bash
.venv/bin/python -m pytest tests/test_service_cli.py -q
```

Expected: FAIL with missing CLI wiring.

- [ ] **Step 3: Implement service wiring and top-level commands**

```python
def poll_once_command() -> int:
    config = load_config()
    service = build_service(config)
    service.poll_once()
    service.drain_running_executions()
    return 0


def serve_command(interval_seconds: int) -> int:
    config = load_config()
    service = build_service(config)
    while True:
        service.poll_once()
        service.drain_running_executions()
        time.sleep(interval_seconds)
```

```python
def poll_once(self) -> None:
    for message in self.email_adapter.poll_once():
        try:
            result = self.controller.handle_inbound(message.envelope, message.parsed_command)
        except Exception as exc:
            self.email_adapter.send_reply(
                to_address=message.envelope["sender"],
                subject=f"{self.config.subject_prefix} rejected",
                body=self.reporting.render_reject(exc),
                request_id=message.envelope["request_id"],
            )
            continue
        if "final_report" in result:
            self.email_adapter.send_reply(
                to_address=message.envelope["sender"],
                subject=f"{self.config.subject_prefix} report {message.parsed_command['cmd']}",
                body=self.reporting.render_reply(result["final_report"]),
                request_id=message.envelope["request_id"],
            )
            continue
        self.email_adapter.send_reply(
            to_address=message.envelope["sender"],
            subject=f"{self.config.subject_prefix} accepted",
            body=self.reporting.render_ack(result),
            request_id=message.envelope["request_id"],
        )


def drain_running_executions(self) -> None:
    for execution in self.store.list_nonterminal_executions():
        outcome = self.runner.poll(execution)
        if outcome is None:
            continue
        report, command = self.controller.finalize_execution(execution, outcome)
        self.email_adapter.send_reply(
            to_address=command.source_sender,
            subject=f"{self.config.subject_prefix} report {command.parsed_command['cmd']}",
            body=self.reporting.render_reply(report),
            request_id=command.request_id,
        )
```

```python
def finalize_execution(self, execution, outcome):
    self.store.finish_execution(execution.execution_id, outcome)
    report = self.reporting.final_or_fallback(
        execution=execution,
        outcome=outcome,
        last_message_path=execution.last_message_path,
    )
    self.store.attach_report(execution.execution_id, report)
    self.store.clear_lock()
    command = self.store.get_command(execution.command_id)
    return report, command
```

```python
def final_or_fallback(self, execution, outcome, last_message_path: str):
    try:
        return self.parse_final_report(Path(last_message_path))
    except Exception:
        checkpoint_path = Path(last_message_path).with_name("checkpoint.md")
        last_known_action = checkpoint_path.read_text() if checkpoint_path.exists() else "report parse failed with no checkpoint"
        return self.build_fallback_report(
            execution_status=outcome.exit_reason,
            current_task=execution.task_name,
            current_session=execution.session_id,
            cwd=execution.cwd,
            last_known_action=last_known_action,
        )
```

- [ ] **Step 4: Run the service/CLI tests to verify they pass**

Run:

```bash
.venv/bin/python -m pytest tests/test_service_cli.py -q
```

Expected: PASS

- [ ] **Step 5: Commit the service loop**

```bash
git add src/mail_controller/service.py src/mail_controller/cli.py tests/test_service_cli.py
git commit -m "feat: add service loop and operational cli"
```

## Task 10: Add End-To-End Acceptance Coverage And Operator Docs

**Files:**
- Modify: `/home/zhaochen/mail.codex/README.md`
- Create: `/home/zhaochen/mail.codex/docs/operations/email-setup.md`
- Modify: `/home/zhaochen/mail.codex/tests/conftest.py`
- Create: `/home/zhaochen/mail.codex/tests/test_e2e_mail_flow.py`
- Test: `/home/zhaochen/mail.codex/tests/test_e2e_mail_flow.py`

- [ ] **Step 1: Write failing end-to-end tests for the core user journeys**

```python
def test_e2e_run_command_creates_session_and_reply(service_harness):
    replies = service_harness.process_mail_and_drain(
        """
        [codex-command]
        request-id: req-200
        cmd: run
        task: mail-controller
        cwd: /tmp/mail-controller
        token: s3cr3t
        prompt:
        start the task
        [/codex-command]
        """
    )
    assert "accepted" in replies[0].lower()
    assert "report_source" in replies[-1]
    assert service_harness.store.list_sessions()


def test_e2e_quoted_old_command_does_not_trigger(service_harness):
    reply = service_harness.process_mail("> [codex-command]\\n> request-id: req-old\\n> cmd: run\\n")
    assert "rejected" in reply.lower()


def test_e2e_query_reuses_existing_session(service_harness):
    service_harness.process_mail_and_drain(
        """
        [codex-command]
        request-id: req-201
        cmd: run
        task: mail-controller
        cwd: /tmp/mail-controller
        token: s3cr3t
        prompt:
        start the task
        [/codex-command]
        """
    )
    before = service_harness.store.count_sessions()
    service_harness.process_mail_and_drain(
        """
        [codex-command]
        request-id: req-202
        cmd: query
        task: mail-controller
        token: s3cr3t
        prompt:
        what is the current state?
        [/codex-command]
        """
    )
    assert service_harness.store.count_sessions() == before
```

- [ ] **Step 2: Run the end-to-end tests to verify they fail**

Run:

```bash
.venv/bin/python -m pytest tests/test_e2e_mail_flow.py -q
```

Expected: FAIL until the service harness and docs-backed scenarios are wired correctly.

- [ ] **Step 3: Implement the service harness fixtures and write the operator docs**

```markdown
## Required environment

- `MAIL_CONTROLLER_SHARED_SECRET`
- `MAIL_CONTROLLER_IMAP_HOST`
- `MAIL_CONTROLLER_IMAP_PORT`
- `MAIL_CONTROLLER_IMAP_USER`
- `MAIL_CONTROLLER_IMAP_PASSWORD`
- `MAIL_CONTROLLER_SMTP_HOST`
- `MAIL_CONTROLLER_SMTP_PORT`
- `MAIL_CONTROLLER_SMTP_USER`
- `MAIL_CONTROLLER_SMTP_PASSWORD`
- `MAIL_CONTROLLER_STATE_DB`
```

```markdown
## Safe recovery workflow

1. Send `[codex-command]` with `cmd: status`
2. If lock is `lost`, send `cmd: recover`
3. Only after recover succeeds, send `force-run` or `force-resume`
```

```python
@pytest.fixture
def service_harness(tmp_path):
    return ServiceHarness(tmp_path)


class ServiceHarness:
    def process_mail_and_drain(self, body: str, sender: str = "ops@example.com", subject: str = "[codex] command"):
        accepted = self.process_mail(body, sender=sender, subject=subject)
        self.drain_running_executions()
        return [accepted, *[message.get_content() for message in self.smtp.sent_messages[-1:]]]
```

- [ ] **Step 4: Run the full test suite to verify the whole plan passes**

Run:

```bash
.venv/bin/python -m pytest -q
```

Expected: PASS

- [ ] **Step 5: Commit the acceptance coverage and docs**

```bash
git add README.md docs/operations/email-setup.md tests/test_e2e_mail_flow.py
git commit -m "feat: finish mail controller v1"
```
