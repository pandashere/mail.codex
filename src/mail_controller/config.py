from __future__ import annotations

from dataclasses import dataclass
import math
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


def _get_path_env(name: str) -> str | None:
    raw_value = os.getenv(name)
    if raw_value is None:
        return None
    value = raw_value.strip()
    if not value:
        raise ConfigError(f"{name} must not be blank")
    return value


def _default_codex_skill_dir() -> Path:
    codex_home_raw = os.getenv("CODEX_HOME")
    if codex_home_raw and codex_home_raw.strip():
        codex_home = Path(codex_home_raw.strip()).expanduser()
    else:
        codex_home = Path.home() / ".codex"
    return codex_home / "skills"


def _parse_int_env(
    name: str,
    default: str,
    *,
    minimum: int | None = None,
    maximum: int | None = None,
) -> int:
    value = os.getenv(name, default)
    try:
        parsed = int(value)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a valid integer") from exc
    if minimum is not None and parsed < minimum:
        raise ConfigError(f"{name} must be >= {minimum}")
    if maximum is not None and parsed > maximum:
        raise ConfigError(f"{name} must be <= {maximum}")
    return parsed


def _parse_float_env(
    name: str,
    default: str,
    *,
    minimum_exclusive: float | None = None,
) -> float:
    value = os.getenv(name, default)
    try:
        parsed = float(value)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a valid float") from exc
    if not math.isfinite(parsed):
        raise ConfigError(f"{name} must be a finite float")
    if minimum_exclusive is not None and parsed <= minimum_exclusive:
        raise ConfigError(f"{name} must be > {minimum_exclusive}")
    return parsed


def load_config() -> Config:
    shared_secret = os.getenv("MAIL_CONTROLLER_SHARED_SECRET")
    if shared_secret is None or not shared_secret.strip():
        raise ConfigError("MAIL_CONTROLLER_SHARED_SECRET is required")
    shared_secret = shared_secret.strip()

    runtime_dir_raw = _get_path_env("MAIL_CONTROLLER_RUNTIME_DIR")
    if runtime_dir_raw:
        runtime_dir = Path(runtime_dir_raw).expanduser()
    else:
        runtime_dir = Path.home() / ".mail-controller" / "runtime"

    state_db_raw = _get_path_env("MAIL_CONTROLLER_STATE_DB")
    if state_db_raw:
        state_db_path = Path(state_db_raw).expanduser()
    else:
        state_db_path = runtime_dir / "state.db"

    codex_skill_dir_raw = _get_path_env("MAIL_CONTROLLER_CODEX_SKILL_DIR")
    if codex_skill_dir_raw:
        codex_skill_dir = Path(codex_skill_dir_raw).expanduser()
    else:
        codex_skill_dir = _default_codex_skill_dir()

    codex_bin = os.getenv("MAIL_CONTROLLER_CODEX_BIN", "codex").strip()
    if not codex_bin:
        raise ConfigError("MAIL_CONTROLLER_CODEX_BIN must not be blank")

    subject_prefix = os.getenv("MAIL_CONTROLLER_SUBJECT_PREFIX", "[codex]").strip()
    if not subject_prefix.strip():
        raise ConfigError("MAIL_CONTROLLER_SUBJECT_PREFIX must not be blank")

    return Config(
        shared_secret=shared_secret,
        state_db_path=state_db_path,
        runtime_dir=runtime_dir,
        codex_bin=codex_bin,
        codex_skill_dir=codex_skill_dir,
        imap_host=os.getenv("MAIL_CONTROLLER_IMAP_HOST", ""),
        imap_port=_parse_int_env("MAIL_CONTROLLER_IMAP_PORT", "993", minimum=1, maximum=65535),
        imap_user=os.getenv("MAIL_CONTROLLER_IMAP_USER", ""),
        imap_password=os.getenv("MAIL_CONTROLLER_IMAP_PASSWORD", ""),
        imap_folder=os.getenv("MAIL_CONTROLLER_IMAP_FOLDER", "INBOX"),
        smtp_host=os.getenv("MAIL_CONTROLLER_SMTP_HOST", ""),
        smtp_port=_parse_int_env("MAIL_CONTROLLER_SMTP_PORT", "465", minimum=1, maximum=65535),
        smtp_user=os.getenv("MAIL_CONTROLLER_SMTP_USER", ""),
        smtp_password=os.getenv("MAIL_CONTROLLER_SMTP_PASSWORD", ""),
        smtp_from=os.getenv("MAIL_CONTROLLER_SMTP_FROM", ""),
        allowed_senders=frozenset(
            item.strip()
            for item in os.getenv("MAIL_CONTROLLER_ALLOWED_SENDERS", "").split(",")
            if item.strip()
        ),
        subject_prefix=subject_prefix,
        poll_interval_seconds=_parse_int_env(
            "MAIL_CONTROLLER_POLL_INTERVAL_SECONDS", "30", minimum=1
        ),
        interrupt_grace_seconds=_parse_float_env(
            "MAIL_CONTROLLER_INTERRUPT_GRACE_SECONDS", "5", minimum_exclusive=0
        ),
        interrupt_hard_stop_seconds=_parse_float_env(
            "MAIL_CONTROLLER_INTERRUPT_HARD_STOP_SECONDS", "2", minimum_exclusive=0
        ),
    )
