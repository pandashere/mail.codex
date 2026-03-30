from __future__ import annotations

import os
from pathlib import Path

import pytest

from mail_controller.config import ConfigError, load_config


@pytest.fixture(autouse=True)
def clear_mail_controller_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in tuple(os.environ):
        if key.startswith("MAIL_CONTROLLER_"):
            monkeypatch.delenv(key, raising=False)


def test_load_config_requires_shared_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MAIL_CONTROLLER_SHARED_SECRET", raising=False)

    with pytest.raises(ConfigError, match="MAIL_CONTROLLER_SHARED_SECRET is required"):
        load_config()


@pytest.mark.parametrize("value", ["", "   "])
def test_load_config_rejects_blank_shared_secret(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("MAIL_CONTROLLER_SHARED_SECRET", value)

    with pytest.raises(ConfigError, match="MAIL_CONTROLLER_SHARED_SECRET"):
        load_config()


def test_load_config_preserves_exact_shared_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    shared_secret = "  topsecret  "
    monkeypatch.setenv("MAIL_CONTROLLER_SHARED_SECRET", shared_secret)

    config = load_config()

    assert config.shared_secret == shared_secret


def test_load_config_parses_values(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAIL_CONTROLLER_SHARED_SECRET", "topsecret")
    monkeypatch.setenv("MAIL_CONTROLLER_STATE_DB", "/tmp/state.db")
    monkeypatch.setenv("MAIL_CONTROLLER_RUNTIME_DIR", "/tmp/runtime")
    monkeypatch.setenv("MAIL_CONTROLLER_CODEX_BIN", "/usr/local/bin/codex")
    monkeypatch.setenv("MAIL_CONTROLLER_CODEX_SKILL_DIR", "/tmp/skills")
    monkeypatch.setenv("MAIL_CONTROLLER_IMAP_HOST", "imap.example.com")
    monkeypatch.setenv("MAIL_CONTROLLER_IMAP_PORT", "1993")
    monkeypatch.setenv("MAIL_CONTROLLER_IMAP_USER", "imap-user")
    monkeypatch.setenv("MAIL_CONTROLLER_IMAP_PASSWORD", "imap-pass")
    monkeypatch.setenv("MAIL_CONTROLLER_IMAP_FOLDER", "Alerts")
    monkeypatch.setenv("MAIL_CONTROLLER_SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("MAIL_CONTROLLER_SMTP_PORT", "1465")
    monkeypatch.setenv("MAIL_CONTROLLER_SMTP_USER", "smtp-user")
    monkeypatch.setenv("MAIL_CONTROLLER_SMTP_PASSWORD", "smtp-pass")
    monkeypatch.setenv("MAIL_CONTROLLER_SMTP_FROM", "bot@example.com")
    monkeypatch.setenv("MAIL_CONTROLLER_ALLOWED_SENDERS", "a@example.com, b@example.com ,, c@example.com ")
    monkeypatch.setenv("MAIL_CONTROLLER_SUBJECT_PREFIX", "[mail]")
    monkeypatch.setenv("MAIL_CONTROLLER_POLL_INTERVAL_SECONDS", "45")
    monkeypatch.setenv("MAIL_CONTROLLER_INTERRUPT_GRACE_SECONDS", "7.5")
    monkeypatch.setenv("MAIL_CONTROLLER_INTERRUPT_HARD_STOP_SECONDS", "3.25")

    config = load_config()

    assert config.shared_secret == "topsecret"
    assert config.state_db_path == Path("/tmp/state.db")
    assert config.runtime_dir == Path("/tmp/runtime")
    assert config.codex_bin == "/usr/local/bin/codex"
    assert config.codex_skill_dir == Path("/tmp/skills")
    assert config.imap_host == "imap.example.com"
    assert config.imap_port == 1993
    assert config.imap_user == "imap-user"
    assert config.imap_password == "imap-pass"
    assert config.imap_folder == "Alerts"
    assert config.smtp_host == "smtp.example.com"
    assert config.smtp_port == 1465
    assert config.smtp_user == "smtp-user"
    assert config.smtp_password == "smtp-pass"
    assert config.smtp_from == "bot@example.com"
    assert config.allowed_senders == frozenset(
        {"a@example.com", "b@example.com", "c@example.com"}
    )
    assert isinstance(config.allowed_senders, frozenset)
    assert config.subject_prefix == "[mail]"
    assert config.poll_interval_seconds == 45
    assert config.interrupt_grace_seconds == 7.5
    assert config.interrupt_hard_stop_seconds == 3.25


def test_load_config_uses_stable_absolute_defaults(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("MAIL_CONTROLLER_SHARED_SECRET", "topsecret")
    monkeypatch.delenv("MAIL_CONTROLLER_RUNTIME_DIR", raising=False)
    monkeypatch.delenv("MAIL_CONTROLLER_STATE_DB", raising=False)
    monkeypatch.chdir(tmp_path)

    config = load_config()
    expected_runtime_dir = Path.home() / ".mail-controller" / "runtime"

    assert config.runtime_dir == expected_runtime_dir
    assert config.runtime_dir.is_absolute()
    assert config.state_db_path == expected_runtime_dir / "state.db"
    assert config.state_db_path.is_absolute()


def test_load_config_default_runtime_dir_uses_home_at_load_time(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("MAIL_CONTROLLER_SHARED_SECRET", "topsecret")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("MAIL_CONTROLLER_RUNTIME_DIR", raising=False)
    monkeypatch.delenv("MAIL_CONTROLLER_STATE_DB", raising=False)

    config = load_config()
    expected_runtime_dir = tmp_path / ".mail-controller" / "runtime"

    assert config.runtime_dir == expected_runtime_dir
    assert config.state_db_path == expected_runtime_dir / "state.db"


def test_load_config_expands_user_for_codex_skill_dir_from_env(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("MAIL_CONTROLLER_SHARED_SECRET", "topsecret")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("MAIL_CONTROLLER_CODEX_SKILL_DIR", "~/skills")

    config = load_config()

    assert config.codex_skill_dir == tmp_path / "skills"


def test_load_config_default_skill_dir_honors_codex_home(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("MAIL_CONTROLLER_SHARED_SECRET", "topsecret")
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / ".codex-custom"))
    monkeypatch.delenv("MAIL_CONTROLLER_CODEX_SKILL_DIR", raising=False)

    config = load_config()

    assert config.codex_skill_dir == (tmp_path / ".codex-custom" / "skills")


@pytest.mark.parametrize(
    ("env_name", "env_value"),
    [
        ("MAIL_CONTROLLER_STATE_DB", ""),
        ("MAIL_CONTROLLER_STATE_DB", "   "),
        ("MAIL_CONTROLLER_RUNTIME_DIR", ""),
        ("MAIL_CONTROLLER_RUNTIME_DIR", "   "),
        ("MAIL_CONTROLLER_CODEX_SKILL_DIR", ""),
        ("MAIL_CONTROLLER_CODEX_SKILL_DIR", "   "),
    ],
)
def test_load_config_rejects_blank_path_env_values(
    monkeypatch: pytest.MonkeyPatch,
    env_name: str,
    env_value: str,
) -> None:
    monkeypatch.setenv("MAIL_CONTROLLER_SHARED_SECRET", "topsecret")
    monkeypatch.setenv(env_name, env_value)

    with pytest.raises(ConfigError, match=env_name):
        load_config()


@pytest.mark.parametrize("value", ["", "   "])
def test_load_config_rejects_blank_subject_prefix(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("MAIL_CONTROLLER_SHARED_SECRET", "topsecret")
    monkeypatch.setenv("MAIL_CONTROLLER_SUBJECT_PREFIX", value)

    with pytest.raises(ConfigError, match="MAIL_CONTROLLER_SUBJECT_PREFIX"):
        load_config()


def test_load_config_normalizes_subject_prefix(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MAIL_CONTROLLER_SHARED_SECRET", "topsecret")
    monkeypatch.setenv("MAIL_CONTROLLER_SUBJECT_PREFIX", "  [mail]  ")

    config = load_config()

    assert config.subject_prefix == "[mail]"


@pytest.mark.parametrize("value", ["", "   "])
def test_load_config_rejects_blank_codex_bin(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("MAIL_CONTROLLER_SHARED_SECRET", "topsecret")
    monkeypatch.setenv("MAIL_CONTROLLER_CODEX_BIN", value)

    with pytest.raises(ConfigError, match="MAIL_CONTROLLER_CODEX_BIN"):
        load_config()


@pytest.mark.parametrize(
    ("env_name", "env_value"),
    [
        ("MAIL_CONTROLLER_IMAP_PORT", "not-an-int"),
        ("MAIL_CONTROLLER_SMTP_PORT", "not-an-int"),
        ("MAIL_CONTROLLER_POLL_INTERVAL_SECONDS", "not-an-int"),
        ("MAIL_CONTROLLER_INTERRUPT_GRACE_SECONDS", "not-a-float"),
        ("MAIL_CONTROLLER_INTERRUPT_HARD_STOP_SECONDS", "not-a-float"),
    ],
)
def test_load_config_invalid_numeric_values_raise_config_error(
    monkeypatch: pytest.MonkeyPatch,
    env_name: str,
    env_value: str,
) -> None:
    monkeypatch.setenv("MAIL_CONTROLLER_SHARED_SECRET", "topsecret")
    monkeypatch.setenv(env_name, env_value)

    with pytest.raises(ConfigError, match=env_name):
        load_config()


@pytest.mark.parametrize(
    ("env_name", "env_value"),
    [
        ("MAIL_CONTROLLER_IMAP_PORT", "0"),
        ("MAIL_CONTROLLER_IMAP_PORT", "65536"),
        ("MAIL_CONTROLLER_SMTP_PORT", "0"),
        ("MAIL_CONTROLLER_SMTP_PORT", "65536"),
        ("MAIL_CONTROLLER_POLL_INTERVAL_SECONDS", "0"),
        ("MAIL_CONTROLLER_POLL_INTERVAL_SECONDS", "-1"),
        ("MAIL_CONTROLLER_INTERRUPT_GRACE_SECONDS", "0"),
        ("MAIL_CONTROLLER_INTERRUPT_GRACE_SECONDS", "-1"),
        ("MAIL_CONTROLLER_INTERRUPT_HARD_STOP_SECONDS", "0"),
        ("MAIL_CONTROLLER_INTERRUPT_HARD_STOP_SECONDS", "-1"),
    ],
)
def test_load_config_invalid_numeric_ranges_raise_config_error(
    monkeypatch: pytest.MonkeyPatch,
    env_name: str,
    env_value: str,
) -> None:
    monkeypatch.setenv("MAIL_CONTROLLER_SHARED_SECRET", "topsecret")
    monkeypatch.setenv(env_name, env_value)

    with pytest.raises(ConfigError, match=env_name):
        load_config()


@pytest.mark.parametrize(
    ("env_name", "env_value"),
    [
        ("MAIL_CONTROLLER_INTERRUPT_GRACE_SECONDS", "nan"),
        ("MAIL_CONTROLLER_INTERRUPT_GRACE_SECONDS", "inf"),
        ("MAIL_CONTROLLER_INTERRUPT_GRACE_SECONDS", "-inf"),
        ("MAIL_CONTROLLER_INTERRUPT_HARD_STOP_SECONDS", "nan"),
        ("MAIL_CONTROLLER_INTERRUPT_HARD_STOP_SECONDS", "inf"),
        ("MAIL_CONTROLLER_INTERRUPT_HARD_STOP_SECONDS", "-inf"),
    ],
)
def test_load_config_rejects_non_finite_interrupt_timings(
    monkeypatch: pytest.MonkeyPatch,
    env_name: str,
    env_value: str,
) -> None:
    monkeypatch.setenv("MAIL_CONTROLLER_SHARED_SECRET", "topsecret")
    monkeypatch.setenv(env_name, env_value)

    with pytest.raises(ConfigError, match=env_name):
        load_config()
