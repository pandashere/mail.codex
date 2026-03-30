from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path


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
    allowed_senders: frozenset[str]
    subject_prefix: str
    poll_interval_seconds: int
    interrupt_grace_seconds: float
    interrupt_hard_stop_seconds: float


def _parse_int_env(name: str, default: str) -> int:
    value = os.getenv(name, default)
    try:
        return int(value)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a valid integer") from exc


def _parse_float_env(name: str, default: str) -> float:
    value = os.getenv(name, default)
    try:
        return float(value)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a valid float") from exc


def load_config() -> Config:
    shared_secret = os.getenv("MAIL_CONTROLLER_SHARED_SECRET")
    if not shared_secret:
        raise ConfigError("MAIL_CONTROLLER_SHARED_SECRET is required")

    return Config(
        shared_secret=shared_secret,
        state_db_path=Path(os.getenv("MAIL_CONTROLLER_STATE_DB", "runtime/state.db")),
        runtime_dir=Path(os.getenv("MAIL_CONTROLLER_RUNTIME_DIR", "runtime")),
        codex_bin=os.getenv("MAIL_CONTROLLER_CODEX_BIN", "codex"),
        codex_skill_dir=Path(
            os.getenv(
                "MAIL_CONTROLLER_CODEX_SKILL_DIR",
                os.path.expanduser("~/.codex/skills"),
            )
        ),
        imap_host=os.getenv("MAIL_CONTROLLER_IMAP_HOST", ""),
        imap_port=_parse_int_env("MAIL_CONTROLLER_IMAP_PORT", "993"),
        imap_user=os.getenv("MAIL_CONTROLLER_IMAP_USER", ""),
        imap_password=os.getenv("MAIL_CONTROLLER_IMAP_PASSWORD", ""),
        imap_folder=os.getenv("MAIL_CONTROLLER_IMAP_FOLDER", "INBOX"),
        smtp_host=os.getenv("MAIL_CONTROLLER_SMTP_HOST", ""),
        smtp_port=_parse_int_env("MAIL_CONTROLLER_SMTP_PORT", "465"),
        smtp_user=os.getenv("MAIL_CONTROLLER_SMTP_USER", ""),
        smtp_password=os.getenv("MAIL_CONTROLLER_SMTP_PASSWORD", ""),
        smtp_from=os.getenv("MAIL_CONTROLLER_SMTP_FROM", ""),
        allowed_senders=frozenset(
            item.strip()
            for item in os.getenv("MAIL_CONTROLLER_ALLOWED_SENDERS", "").split(",")
            if item.strip()
        ),
        subject_prefix=os.getenv("MAIL_CONTROLLER_SUBJECT_PREFIX", "[codex]"),
        poll_interval_seconds=_parse_int_env(
            "MAIL_CONTROLLER_POLL_INTERVAL_SECONDS", "30"
        ),
        interrupt_grace_seconds=_parse_float_env(
            "MAIL_CONTROLLER_INTERRUPT_GRACE_SECONDS", "5"
        ),
        interrupt_hard_stop_seconds=_parse_float_env(
            "MAIL_CONTROLLER_INTERRUPT_HARD_STOP_SECONDS", "2"
        ),
    )
