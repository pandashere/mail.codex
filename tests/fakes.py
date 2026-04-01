from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

from mail_controller.store import Store


@dataclass(frozen=True)
class FakeStartResult:
    started: bool
    codex_thread_id: str
    pid: int
    process_group_id: int


@dataclass(frozen=True)
class FakeInterruptOutcome:
    exit_reason: str


class FakeRunner:
    def __init__(
        self,
        *,
        process_is_alive: bool = True,
        kill_succeeds: bool = True,
        interrupt_exit_reason: str = "interrupted",
        started_thread_id: str = "thread-fake",
        start_succeeds: bool = True,
        resume_succeeds: bool | None = None,
        start_raises: bool = False,
        resume_raises: bool = False,
        started_pid: int = 111,
        started_process_group_id: int = 222,
        resumed_pid: int = 333,
        resumed_process_group_id: int = 444,
        on_start: object | None = None,
        on_resume: object | None = None,
        on_interrupt: object | None = None,
        on_process_is_alive: object | None = None,
    ) -> None:
        self.process_is_alive_value = process_is_alive
        self.kill_succeeds = kill_succeeds
        self.interrupt_exit_reason = interrupt_exit_reason
        self.started_thread_id = started_thread_id
        self.start_succeeds = start_succeeds
        self.resume_succeeds = start_succeeds if resume_succeeds is None else resume_succeeds
        self.start_raises = start_raises
        self.resume_raises = resume_raises
        self.started_pid = started_pid
        self.started_process_group_id = started_process_group_id
        self.resumed_pid = resumed_pid
        self.resumed_process_group_id = resumed_process_group_id
        self.on_start = on_start
        self.on_resume = on_resume
        self.on_interrupt = on_interrupt
        self.on_process_is_alive = on_process_is_alive

        self.start_calls = 0
        self.resume_calls = 0
        self.interrupt_calls = 0
        self.kill_orphan_calls = 0
        self.poll_calls = 0
        self._polled_execution_ids: set[str] = set()

    def start(self, *, execution: object, session: object, prompt: str, schema_path: Path, output_path: Path) -> FakeStartResult:
        self.start_calls += 1
        if callable(self.on_start):
            self.on_start(
                execution=execution,
                session=session,
                prompt=prompt,
                schema_path=schema_path,
                output_path=output_path,
            )
        if self.start_raises:
            raise RuntimeError("start failed")
        if not self.start_succeeds:
            return FakeStartResult(
                started=False,
                codex_thread_id=self.started_thread_id,
                pid=self.started_pid,
                process_group_id=self.started_process_group_id,
            )
        return FakeStartResult(
            started=True,
            codex_thread_id=self.started_thread_id,
            pid=self.started_pid,
            process_group_id=self.started_process_group_id,
        )

    def resume(self, *, execution: object, session: object, prompt: str, output_path: Path) -> FakeStartResult:
        self.resume_calls += 1
        if callable(self.on_resume):
            self.on_resume(
                execution=execution,
                session=session,
                prompt=prompt,
                output_path=output_path,
            )
        if self.resume_raises:
            raise RuntimeError("resume failed")
        if not self.resume_succeeds:
            return FakeStartResult(
                started=False,
                codex_thread_id=self.started_thread_id,
                pid=self.resumed_pid,
                process_group_id=self.resumed_process_group_id,
            )
        return FakeStartResult(
            started=True,
            codex_thread_id=self.started_thread_id,
            pid=self.resumed_pid,
            process_group_id=self.resumed_process_group_id,
        )

    def interrupt(self, execution: object, grace_seconds: float, hard_stop_seconds: float) -> FakeInterruptOutcome:
        del grace_seconds, hard_stop_seconds
        assert (getattr(execution, "pid", None) or 0) > 0
        assert (getattr(execution, "process_group_id", None) or 0) > 0
        self.interrupt_calls += 1
        if callable(self.on_interrupt):
            self.on_interrupt(execution=execution)
        return FakeInterruptOutcome(exit_reason=self.interrupt_exit_reason)

    def process_is_alive(self, execution: object) -> bool:
        assert (getattr(execution, "pid", None) or 0) > 0
        assert (getattr(execution, "process_group_id", None) or 0) > 0
        if callable(self.on_process_is_alive):
            return bool(self.on_process_is_alive(execution=execution))
        return self.process_is_alive_value

    def kill_orphan(self, execution: object) -> bool:
        assert (getattr(execution, "pid", None) or 0) > 0
        assert (getattr(execution, "process_group_id", None) or 0) > 0
        self.kill_orphan_calls += 1
        return self.kill_succeeds

    def poll(self, execution: object):
        execution_id = str(getattr(execution, "execution_id"))
        self.poll_calls += 1
        if execution_id in self._polled_execution_ids:
            return None
        self._polled_execution_ids.add(execution_id)
        return {"exit_reason": "completed", "state": "ended"}

    def capture_thread_id(self, started: object, *, default: str = "", timeout_seconds: float = 0.1) -> str:
        del timeout_seconds
        thread_id = getattr(started, "codex_thread_id", "") or ""
        if thread_id:
            return str(thread_id)
        return default


class FakeBootstrap:
    def __init__(self, *, skill_missing: bool = False) -> None:
        self.skill_missing = skill_missing
        self.verify_calls = 0

    def verify_skill_installed(self, skill_dir: Path, skill_name: str) -> Path:
        del skill_dir, skill_name
        self.verify_calls += 1
        if self.skill_missing:
            raise RuntimeError("required skill missing: mail-controller-execution")
        return Path("/tmp/mail-controller-execution/SKILL.md")

    def schema_path(self) -> Path:
        return Path("/tmp/final_report.schema.json")

    def build_bootstrap_prompt(
        self,
        *,
        skill_name: str,
        execution_context_path: Path,
        task_context_path: Path,
        checkpoint_path: Path,
    ) -> str:
        del execution_context_path, task_context_path, checkpoint_path
        return f"use-skill:{skill_name}"


def make_store(tmp_path: Path) -> Store:
    store = Store(tmp_path / "state.db")
    store.initialize()
    return store


def make_config(tmp_path: Path) -> SimpleNamespace:
    skill_dir = tmp_path / "skills"
    (skill_dir / "mail-controller-execution").mkdir(parents=True, exist_ok=True)
    (skill_dir / "mail-controller-execution" / "SKILL.md").write_text(
        "\n".join(
            [
                "checkpoint",
                "final JSON report",
                "execution_context.json",
                "task_context.md",
                "report_schema_path",
                "matches the report schema exactly",
                "Do not add extra fields",
                "bootstrap_skill_loaded=true",
            ]
        )
    )
    return SimpleNamespace(
        runtime_dir=tmp_path / "runtime",
        codex_skill_dir=skill_dir,
        subject_prefix="[codex]",
        interrupt_grace_seconds=0.1,
        interrupt_hard_stop_seconds=0.1,
    )


def seed_active_execution(
    store: Store,
    *,
    task_name: str = "task-a",
    cwd: str = "/tmp/task-a",
    session_id: str = "session-a",
    lock_state: str = "running",
    sender: str = "ops@example.com",
    request_id: str = "req-seed",
) -> str:
    if store.find_task(task_name) is None:
        store.create_task(task_name, cwd)
    try:
        store.get_session(session_id)
    except ValueError:
        store.create_session(session_id, task_name, cwd)
    command = store.record_command(
        source_type="mail",
        sender=sender,
        request_id=request_id,
        message_id=f"msg-{request_id}",
        parsed_command={"cmd": "run", "task": task_name},
    )
    execution = store.create_execution(command.command_id, session_id)
    store.bind_process_identity(execution.execution_id, 111, 222)
    store.transfer_lock_to(execution.execution_id, lock_state=lock_state)
    return execution.execution_id
