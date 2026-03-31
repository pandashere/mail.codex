from __future__ import annotations

from pathlib import Path


def verify_skill_installed(skill_dir: Path, skill_name: str) -> Path:
    skill_path = skill_dir / skill_name / "SKILL.md"
    if not skill_path.exists():
        raise RuntimeError(f"required skill missing: {skill_name}")
    content = skill_path.read_text()
    required_markers = [
        "checkpoint",
        "final JSON report",
        "execution_context.json",
        "task_context.md",
        "report_schema_path",
        "matches the report schema exactly",
        "Do not add extra fields",
        "bootstrap_skill_loaded=true",
    ]
    if any(marker not in content for marker in required_markers):
        raise RuntimeError(f"invalid skill contract: {skill_name}")
    return skill_path


def build_bootstrap_prompt(
    skill_name: str,
    execution_context_path: Path,
    task_context_path: Path,
    checkpoint_path: Path,
) -> str:
    return (
        f"Use skill {skill_name}. "
        f"Read {execution_context_path}, {task_context_path}, and {checkpoint_path} before acting. "
        f"In {execution_context_path}, locate report_schema_path and read that JSON Schema. "
        "Do not rely on --output-schema being available (e.g. resume/query flows). "
        "Your final JSON report must match the report schema exactly (no extra fields), "
        "and include bootstrap_skill_loaded=true."
    )
