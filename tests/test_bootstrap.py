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

