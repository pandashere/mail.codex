import pytest
from pathlib import Path

from mail_controller.bootstrap import build_bootstrap_prompt, verify_skill_installed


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


def test_verify_skill_contract_requires_bootstrap_ack(tmp_path: Path):
    skill_dir = tmp_path / "mail-controller-execution"
    skill_dir.mkdir()
    (skill_dir / "SKILL.md").write_text(
        "\n".join(
            [
                "checkpoint",
                "final JSON report referencing execution_context.json and task_context.md",
                "execution_context.json",
                "task_context.md",
            ]
        )
    )

    with pytest.raises(RuntimeError):
        verify_skill_installed(tmp_path, "mail-controller-execution")


def test_verify_skill_contract_accepts_valid_skill(tmp_path: Path):
    skill_dir = tmp_path / "mail-controller-execution"
    skill_dir.mkdir()
    (skill_dir / "SKILL.md").write_text(
        "\n".join(
            [
                "checkpoint",
                "final JSON report referencing execution_context.json and task_context.md",
                "execution_context.json",
                "task_context.md",
                "bootstrap_skill_loaded=true",
            ]
        )
    )

    skill_path = verify_skill_installed(tmp_path, "mail-controller-execution")
    assert skill_path == skill_dir / "SKILL.md"
