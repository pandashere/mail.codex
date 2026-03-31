from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import select
import signal
import subprocess


@dataclass(frozen=True)
class RunnerStartResult:
    started: bool
    codex_thread_id: str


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
        return RunnerStartResult(started=True, codex_thread_id=payload["thread_id"])

    def start_fake_long_running(self, argv: list[str]) -> RunnerHandle:
        handle = self._spawn([self.codex_bin, *argv], cwd=self.work_root)
        self._wait_for_child_ready(handle, timeout_seconds=1.0)
        return handle

    def interrupt(
        self,
        handle: RunnerHandle,
        grace_seconds: float,
        hard_stop_seconds: float,
    ) -> InterruptOutcome:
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

    def _wait_dead(self, handle: RunnerHandle, timeout_seconds: float) -> bool:
        try:
            handle.process.wait(timeout=max(timeout_seconds, 0.0))
            return True
        except subprocess.TimeoutExpired:
            return False

    def _send_signal(self, handle: RunnerHandle, signum: signal.Signals) -> None:
        try:
            os.killpg(handle.process_group_id, signum)
        except ProcessLookupError:
            return

    def _wait_for_child_ready(self, handle: RunnerHandle, timeout_seconds: float) -> None:
        stdout = handle.process.stdout
        if stdout is None:
            return
        ready, _, _ = select.select([stdout.fileno()], [], [], max(timeout_seconds, 0.0))
        if ready:
            stdout.readline()
