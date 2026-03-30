# Mail Controller Bootstrap Design

## Objective
Prepare the mail-controller workspace with the directories, metadata, CLI entry point, and a smoke test referred to in Task 1 so future work has a clean Python project base and documented workflow.

## Context
- This worktree currently only contains documentation scaffolding; the package directories, CLI code, and tests must be created.
- Task 1 already enumerates the CLI commands (`poll-once`, `serve`, `recover`), the test expectations, and the README update.
- We must treat this as a TDD exercise: write the smoke test first, watch it fail, then add the minimal CLI to satisfy it.

## Requirements
1. Create the package layout (`src/mail_controller`), CLI module, and an empty package initializer.
2. Provide a CLI parser that exposes `poll-once`, `serve`, and `recover` subcommands, plus a `main` entry point returning `0` after parsing.
3. Add a top-level `pyproject.toml` with the provided project metadata, dependencies, and script/table definitions.
4. Introduce a smoke test that verifies the three subcommands exist.
5. Document the project and CLI usage in `README.md`.
6. Set up representative directories for tests, fixtures, scripts, schemas, docs, and skills according to Step 1.
7. Initialize and configure a `.venv`, install tooling, and ensure the test fails before the CLI exists and passes afterward.

## Approaches
1. **Minimal argparse-based CLI (Recommended).** Implement `build_parser` using `argparse.ArgumentParser`, add the three subcommands without extra options, and parse via `main`. This keeps dependencies at the Python standard library, matches the explicit instructions in Task 1, and keeps the smoke test tight. Trade-offs: no shared helper library, but none is needed yet.
2. **Click/Typer-based CLI.** Use a third-party CLI framework to automatically manage subcommands. Pros: nicer user experience as the CLI grows; cons: extra dependency, more to maintain, not requested in Task 1, and makes the smoke test more complex.
3. **Config-driven command registry.** Define commands via data structures read by the parser builder to make future extension easier. Pros: easier to add new commands without editing parser logic; cons: premature abstraction before a single CLI module exists.

## Recommended Plan
Follow Approach 1: create a parser builder that registers the three commands directly in code, expose `main`, and use `pyproject` metadata to install the script. Keep the code minimal until tests force additional requirements. Document how to run the CLI and tests in `README.md`.

## Testing/TDD Notes
- Write `tests/test_cli_smoke.py` first, asserting that `build_parser` exposes the three subcommand names.
- Run `python -m pytest tests/test_cli_smoke.py -q` expecting failure (`ModuleNotFoundError` or missing `build_parser`).
- After the failure, add `src/mail_controller/cli.py` with the parser and `main`, rerun the test to confirm it passes.
- After the CLI works, install the editable package with `.venv/bin/pip install -e .[dev]` so the test runs against the package entry points.

## Documentation
`README.md` should explain the purpose of the package, how to install the `.venv`, run tests (including the smoke test command), and how to invoke the CLI (via `mail-controller` or `python -m mail_controller.cli`).

## Notes
- Existing `.gitignore` already excludes `.venv/`, cached artifacts, and runtime files, so no further entries are required unless additional artifacts appear.
- All directories listed in Step 1 will be created under the worktree; no contents are needed yet.
- Once the spec is saved, it should be reviewed before moving to writing the plan and implementation.
