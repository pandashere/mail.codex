from __future__ import annotations

from dataclasses import dataclass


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
