from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping


@dataclass(frozen=True)
class ExecutionContextPaths:
    execution_context_path: Path
    task_context_path: Path
    checkpoint_path: Path


def write_execution_context(base_dir: Path, payload: Mapping[str, Any]) -> ExecutionContextPaths:
    base_dir.mkdir(parents=True, exist_ok=True)

    execution_context_path = base_dir / "execution_context.json"
    task_context_path = base_dir / "task_context.md"
    checkpoint_path = base_dir / "checkpoint.md"

    execution_context_path.write_text(json.dumps(dict(payload), indent=2, sort_keys=True))

    if not task_context_path.exists():
        task_context_path.write_text("# Task Context\n")
    if not checkpoint_path.exists():
        checkpoint_path.write_text("# Checkpoint\n")

    return ExecutionContextPaths(
        execution_context_path=execution_context_path,
        task_context_path=task_context_path,
        checkpoint_path=checkpoint_path,
    )

