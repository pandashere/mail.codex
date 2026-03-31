import os
import subprocess
from pathlib import Path


def test_install_skill_script_uses_script_relative_path(tmp_path: Path):
    repo_root = Path(__file__).resolve().parents[1]
    script_path = repo_root / "scripts" / "install_skill.sh"
    run_dir = tmp_path / "outside"
    run_dir.mkdir()

    env = os.environ.copy()
    env["CODEX_HOME"] = str(tmp_path / "codex-home")

    subprocess.run(
        ["/bin/bash", str(script_path)],
        check=True,
        cwd=run_dir,
        env=env,
    )

    installed_skill = tmp_path / "codex-home" / "skills" / "mail-controller-execution" / "SKILL.md"
    assert installed_skill.exists()
    content = installed_skill.read_text()
    assert content == (repo_root / "skills" / "mail-controller-execution" / "SKILL.md").read_text()
    # The skill contract must align with the final-report validator: JSON must match the
    # report schema exactly (no extra fields), and it must include bootstrap_skill_loaded=true.
    assert "report_schema_path" in content
    assert "matches the report schema exactly" in content
    assert "bootstrap_skill_loaded" in content
    assert "Do not add extra fields" in content
