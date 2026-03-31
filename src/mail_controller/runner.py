from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import select
import signal
import subprocess
import time
from typing import Any


@dataclass(frozen=True)
class RunnerStartResult:
    started: bool
    codex_thread_id: str
    pid: int
    process_group_id: int
    process: subprocess.Popen[str] | None = None


@dataclass
class RunnerHandle:
    process: subprocess.Popen[str]
    pid: int
    process_group_id: int


@dataclass(frozen=True)
class InterruptOutcome:
    exit_reason: str


class CodexRunner:
    def __init__(self, *, codex_bin: str, work_root: Path) -> None:
        self.codex_bin = codex_bin
        self.work_root = work_root

    def build_run_argv(self, *, prompt: str, schema_path: Path, output_path: Path) -> list[str]:
        return [
            self.codex_bin,
            "exec",
            prompt,
            "--json",
            "--output-last-message",
            str(output_path),
            "--output-schema",
            str(schema_path),
        ]

    def build_resume_argv(self, *, session_id: str, prompt: str, output_path: Path) -> list[str]:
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

    def parse_start_result(self, json_line: str) -> RunnerStartResult:
        payload = json.loads(json_line)
        return RunnerStartResult(
            started=True,
            codex_thread_id=str(payload["thread_id"]),
            pid=-1,
            process_group_id=-1,
            process=None,
        )

    def start(self, *, execution: Any, session: Any, prompt: str, schema_path: Path, output_path: Path) -> RunnerStartResult:
        del execution
        argv = self.build_run_argv(prompt=prompt, schema_path=schema_path, output_path=output_path)
        handle = self._spawn(argv, cwd=Path(str(getattr(session, "cwd"))))
        return RunnerStartResult(
            started=True,
            codex_thread_id="",
            pid=handle.pid,
            process_group_id=handle.process_group_id,
            process=handle.process,
        )

    def resume(self, *, execution: Any, session: Any, prompt: str, output_path: Path) -> RunnerStartResult:
        del execution
        session_id = str(getattr(session, "codex_thread_id", "") or getattr(session, "session_id", ""))
        argv = self.build_resume_argv(session_id=session_id, prompt=prompt, output_path=output_path)
        handle = self._spawn(argv, cwd=Path(str(getattr(session, "cwd"))))
        return RunnerStartResult(
            started=True,
            codex_thread_id="",
            pid=handle.pid,
            process_group_id=handle.process_group_id,
            process=handle.process,
        )

    def capture_thread_id(self, started: Any, *, default: str = "", timeout_seconds: float = 0.1) -> str:
        thread_id = getattr(started, "codex_thread_id", "") or ""
        if thread_id:
            return str(thread_id)
        process = getattr(started, "process", None)
        if process is None:
            return default
        return self._read_thread_id(process, timeout_seconds=timeout_seconds) or default

    def poll(self, execution: Any) -> dict[str, str] | None:
        pid = getattr(execution, "pid", None)
        if pid is None:
            if getattr(execution, "state", None) == "starting":
                return None
            return {"exit_reason": "failed", "state": "ended"}
        if int(pid) <= 0:
            return {"exit_reason": "failed", "state": "ended"}
        try:
            waited_pid, status = os.waitpid(int(pid), os.WNOHANG)
        except ChildProcessError:
            waited_pid, status = 0, 0
        if waited_pid == 0:
            if self.process_is_alive(execution):
                return None
            return {"exit_reason": "failed", "state": "ended"}
        if os.WIFEXITED(status):
            exit_code = os.WEXITSTATUS(status)
            exit_reason = "completed" if exit_code == 0 else "failed"
            return {"exit_reason": exit_reason, "state": "ended"}
        if os.WIFSIGNALED(status):
            signum = os.WTERMSIG(status)
            if signum in {signal.SIGINT, signal.SIGTERM}:
                return {"exit_reason": "interrupted", "state": "ended"}
            if signum == signal.SIGKILL:
                return {"exit_reason": "force_killed", "state": "ended"}
            return {"exit_reason": "failed", "state": "ended"}
        if self.process_is_alive(execution):
            return None
        return {"exit_reason": "failed", "state": "ended"}

    def process_is_alive(self, execution: Any) -> bool:
        pid = getattr(execution, "pid", None)
        if pid is None:
            return False
        if int(pid) <= 0:
            return False
        try:
            os.kill(int(pid), 0)
            return True
        except OSError:
            return False

    def kill_orphan(self, execution: Any) -> bool:
        process_group_id = getattr(execution, "process_group_id", None)
        if process_group_id is None:
            return False
        if int(process_group_id) <= 0:
            return False
        try:
            os.killpg(int(process_group_id), signal.SIGKILL)
        except OSError:
            return False
        return True

    def start_fake_long_running(self, argv: list[str]) -> RunnerHandle:
        handle = self._spawn([self.codex_bin, *argv], cwd=self.work_root)
        self._wait_for_child_ready(handle, timeout_seconds=1.0)
        return handle

    def interrupt(
        self,
        handle: Any,
        grace_seconds: float,
        hard_stop_seconds: float,
    ) -> InterruptOutcome:
        process_group_id = getattr(handle, "process_group_id", None)
        if process_group_id is None:
            return InterruptOutcome(exit_reason="lost")
        if int(process_group_id) <= 0:
            return InterruptOutcome(exit_reason="lost")
        self._send_signal(handle, signal.SIGINT)
        if self._wait_dead(handle, grace_seconds):
            return InterruptOutcome(exit_reason="interrupted")
        self._send_signal(handle, signal.SIGTERM)
        if self._wait_dead(handle, hard_stop_seconds):
            return InterruptOutcome(exit_reason="force_killed")
        self._send_signal(handle, signal.SIGKILL)
        if self._wait_dead(handle, hard_stop_seconds):
            return InterruptOutcome(exit_reason="force_killed")
        return InterruptOutcome(exit_reason="lost")

    def _spawn(self, argv: list[str], *, cwd: Path) -> RunnerHandle:
        process = subprocess.Popen(
            argv,
            cwd=str(cwd),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
        return RunnerHandle(
            process=process,
            pid=process.pid,
            process_group_id=os.getpgid(process.pid),
        )

    def _wait_dead(self, handle: Any, timeout_seconds: float) -> bool:
        process = getattr(handle, "process", None)
        if process is not None:
            try:
                process.wait(timeout=max(timeout_seconds, 0.0))
                return True
            except subprocess.TimeoutExpired:
                return False

        pid = getattr(handle, "pid", None)
        if pid is None:
            return True
        pid_int = int(pid)
        deadline = time.monotonic() + max(timeout_seconds, 0.0)
        while time.monotonic() < deadline:
            if self._waitpid_dead(pid_int):
                return True
            if not self._pid_is_alive(pid_int):
                return True
            time.sleep(0.01)
        return self._waitpid_dead(pid_int) or not self._pid_is_alive(pid_int)

    def _pid_is_alive(self, pid: int) -> bool:
        try:
            os.kill(pid, 0)
        except OSError:
            return False
        return True

    def _waitpid_dead(self, pid: int) -> bool:
        try:
            waited_pid, _ = os.waitpid(pid, os.WNOHANG)
        except ChildProcessError:
            return False
        return waited_pid == pid

    def _send_signal(self, handle: Any, signum: signal.Signals) -> None:
        process_group_id = getattr(handle, "process_group_id", None)
        if process_group_id is None:
            return
        if int(process_group_id) <= 0:
            return
        try:
            os.killpg(int(process_group_id), signum)
        except ProcessLookupError:
            return

    def _wait_for_child_ready(self, handle: RunnerHandle, timeout_seconds: float) -> None:
        stdout = handle.process.stdout
        if stdout is None:
            return
        ready, _, _ = select.select([stdout.fileno()], [], [], max(timeout_seconds, 0.0))
        if ready:
            stdout.readline()

    def _read_thread_id(self, process: subprocess.Popen[str], *, timeout_seconds: float = 0.1) -> str:
        stdout = process.stdout
        if stdout is None:
            return ""
        ready, _, _ = select.select([stdout.fileno()], [], [], max(timeout_seconds, 0.0))
        if not ready:
            return ""
        line = stdout.readline().strip()
        if not line:
            return ""
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            return ""
        thread_id = payload.get("thread_id")
        if isinstance(thread_id, str):
            return thread_id
        return ""
