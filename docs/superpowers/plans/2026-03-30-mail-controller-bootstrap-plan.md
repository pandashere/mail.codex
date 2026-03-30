I'm using the writing-plans skill to create the implementation plan.

# Mail Controller Bootstrap Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Establish the mail-controller workspace with the directories, metadata, CLI parser, and smoke test described in Task 1 so future development starts from a working scaffold.

**Architecture:** A very small CLI layer sits in `src/mail_controller/cli.py`, exposes a tiny argparse-based parser that registers three subcommands, and is wired in `pyproject.toml` so `mail-controller` installs as a script. Tests rely on this parser API to verify commands exist.

**Tech Stack:** Python 3.12, `argparse`, `pytest`, editable installs via `pip`/`.venv`.

---

### Task 1: Workspace scaffolding and tooling

**Files:**
- Modify: `.gitignore` (no changes unless new exclusions are needed after inspection)
- Create: directories listed in Task 1 (via shell commands)
- Test: none

- [ ] **Step 1: Create package/test/docs scaffolding**
  Run: `mkdir -p src/mail_controller tests tests/fixtures/mail tests/scripts schemas skills/mail-controller-execution docs/operations scripts`
  Expected: directories created without error.

- [ ] **Step 2: Create virtual environment and install tooling**
  Run: `python -m venv .venv`
  Expected: `.venv/` folder with Python installed.

- [ ] **Step 3: Install packaging/test dependencies**
  Run: `.venv/bin/pip install --upgrade pip setuptools wheel pytest`
  Expected: installs succeed, `pip` prints updated versions.

### Task 2: CLI smoke test (red)

**Files:**
- Create: `tests/test_cli_smoke.py`
- Test: `tests/test_cli_smoke.py`

- [ ] **Step 1: Write failing smoke test**
  Add the test that imports `build_parser` and asserts the subcommand names.

- [ ] **Step 2: Run the smoke test to confirm failure**
  Run: `.venv/bin/python -m pytest tests/test_cli_smoke.py -q`
  Expected: FAIL (module or function missing) to prove test is exercising missing CLI CLI API.

### Task 3: CLI implementation (green)

**Files:**
- Create: `src/mail_controller/__init__.py`
- Create: `src/mail_controller/cli.py`
- Test: `tests/test_cli_smoke.py`

- [ ] **Step 1: Implement minimal CLI parser and entry point**
  Add the parser builder and `main` that registers `poll-once`, `serve`, `recover` using `argparse`. `main` should parse and return `0`.

- [ ] **Step 2: Rerun smoke test for success**
  Run: `.venv/bin/python -m pytest tests/test_cli_smoke.py -q`
  Expected: PASS, proving the parser exposes the three commands.

### Task 4: Packaging and documentation

**Files:**
- Create: `pyproject.toml`
- Create: `README.md`
- Test: none

- [ ] **Step 1: Add `pyproject.toml` metadata**
  File content per Task 1 section, including `[project.scripts]` entry.

- [ ] **Step 2: Write README with instructions**
  Document project purpose, how to activate `.venv`, run the smoke test, and invoke `mail-controller`.

### Task 5: Editable install and test rerun

**Files:**
- Test: `tests/test_cli_smoke.py`

- [ ] **Step 1: Install editable package with dev deps**
  Run: `.venv/bin/pip install -e .[dev]`
  Expected: install completes successfully.

- [ ] **Step 2: Run smoke test again**
  Run: `.venv/bin/python -m pytest tests/test_cli_smoke.py -q`
  Expected: PASS (ensures editable install works with CLI code).

- [ ] **Step 3: Run full test suite (same file)**
  Run: `.venv/bin/python -m pytest tests/test_cli_smoke.py -q`
  Expected: PASS (no regressions).

### Task 6: Commit scaffold

**Files:**
- Modify/Create: `.gitignore`, `pyproject.toml`, `src/mail_controller/__init__.py`, `src/mail_controller/cli.py`, `README.md`, `tests/test_cli_smoke.py`, spec and plan docs

- [ ] **Step 1: Stage files**
  Run: `git add .gitignore pyproject.toml README.md src/mail_controller/__init__.py src/mail_controller/cli.py tests/test_cli_smoke.py docs/superpowers/specs/2026-03-30-mail-controller-bootstrap-design.md docs/superpowers/plans/2026-03-30-mail-controller-bootstrap-plan.md`

- [ ] **Step 2: Commit changes**
  Run: `git commit -m "chore: scaffold mail controller project"`
  Expected: Commit succeeds with a single commit message covering the bootstrap.
