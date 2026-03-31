# Mail Controller

A tiny CLI shim that will eventually orchestrate email-driven tasks inside Codex. The bootstrap defines the parser, CLI scripts, and a smoke test so future work can grow in a structured workspace.

## Setup

1. Ensure you have Python 3.12 or later installed.
2. Create the virtual environment and activate it:

```bash
python -m venv .venv
source .venv/bin/activate
```

3. Install tooling and dev dependencies:

```bash
pip install --upgrade pip setuptools wheel
pip install -e '.[dev]'
```

## Running the smoke test

The smoke test verifies that the CLI exposes the required subcommands:

```bash
pytest tests/test_cli_smoke.py -q
```

After installing in editable mode or running `pip install -e .[dev]`, simply rerun the same command inside the activated `.venv`.

## End-to-end acceptance test

The acceptance flow test covers run/query behavior and quoted-command rejection through the service harness:

```bash
pytest tests/test_e2e_mail_flow.py -q
```

## Operations guide

For required environment variables and recovery workflow, see:

- `docs/operations/email-setup.md`

## CLI usage

After installing the package via `pip install -e .[dev]`, you can run the CLI script:

```
mail-controller poll-once
mail-controller serve
mail-controller recover
```

All commands currently only parse arguments and exit successfully; business logic will follow in later work.
