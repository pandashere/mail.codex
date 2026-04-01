from __future__ import annotations

from dataclasses import asdict, is_dataclass
import json
from pathlib import Path
from typing import Any

from mail_controller.models import FINAL_REPORT_ENUMS, FinalReport

_VALID_EXECUTION_STATUSES = set(FINAL_REPORT_ENUMS["execution_status"])
_EXIT_REASON_STATUS_MAP = {
    "force_killed": "interrupted",
}
_RECOVERY_REASON_STATUS_MAP = {
    "process_missing": "lost",
    "process_killed": "interrupted",
    "stale_running_lock": "lost",
}


def normalize_execution_status(exit_reason: str) -> str:
    if exit_reason in _VALID_EXECUTION_STATUSES:
        return exit_reason
    if exit_reason in _EXIT_REASON_STATUS_MAP:
        return _EXIT_REASON_STATUS_MAP[exit_reason]
    return "failed"


def parse_final_report(last_message_path: Path) -> FinalReport:
    payload: Any = json.loads(last_message_path.read_text())
    if not isinstance(payload, dict):
        raise ValueError("final report payload must be a JSON object")
    return FinalReport.from_dict(payload)


def build_fallback_report(
    *,
    execution_status: str,
    current_task: str,
    current_session: str,
    cwd: str,
    last_known_action: str,
) -> FinalReport:
    normalized_status = normalize_execution_status(execution_status)
    return FinalReport.from_dict(
        {
            "execution_status": normalized_status,
            "report_source": "controller_fallback",
            "bootstrap_skill_loaded": True,
            "summary": f"controller fallback report ({normalized_status})",
            "current_task": current_task,
            "current_session": current_session,
            "cwd": cwd,
            "last_known_action": last_known_action,
            "completed_work": [],
            "modified_files": [],
            "pending_work": [],
            "needs_attention": True,
        }
    )


def build_recovery_report(execution: object, *, reason: str) -> FinalReport:
    execution_status = _RECOVERY_REASON_STATUS_MAP.get(reason, "lost")
    return FinalReport.from_dict(
        {
            "execution_status": execution_status,
            "report_source": "controller_fallback",
            "bootstrap_skill_loaded": True,
            "summary": f"controller recovery report ({reason})",
            "current_task": str(getattr(execution, "task_name", "")),
            "current_session": str(getattr(execution, "session_id", "")),
            "cwd": str(getattr(execution, "cwd", "")),
            "last_known_action": reason,
            "completed_work": ["Recovered controller state for a stuck execution."],
            "modified_files": [],
            "pending_work": [],
            "needs_attention": True,
        }
    )


def _read_checkpoint_last_known_action(last_message_path: Path) -> str:
    checkpoint_path = last_message_path.with_name("checkpoint.md")
    if checkpoint_path.exists():
        checkpoint_text = checkpoint_path.read_text().strip()
        if checkpoint_text:
            return checkpoint_text
    return "report parse failed with no checkpoint"


def final_or_fallback(execution: object, outcome: object, last_message_path: Path) -> FinalReport:
    try:
        return parse_final_report(last_message_path)
    except Exception:
        return build_fallback_report(
            execution_status=str(getattr(outcome, "exit_reason", "failed")),
            current_task=str(getattr(execution, "task_name", "")),
            current_session=str(getattr(execution, "session_id", "")),
            cwd=str(getattr(execution, "cwd", "")),
            last_known_action=_read_checkpoint_last_known_action(last_message_path),
        )


def render_ack(result: dict[str, Any]) -> str:
    return json.dumps(result, sort_keys=True)


def render_reply(report: dict[str, Any] | FinalReport) -> str:
    payload: dict[str, Any]
    if isinstance(report, dict):
        payload = report
    elif is_dataclass(report):
        payload = asdict(report)
    else:
        payload = {"summary": str(report)}
    return json.dumps(payload, sort_keys=True, indent=2)


def render_reject(exc: Exception) -> str:
    return f"rejected: {exc}"
