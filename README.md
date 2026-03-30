# Mail Controller

A tiny CLI shim that will eventually orchestrate email-driven tasks inside Codex. The bootstrap defines the parser, CLI scripts, and a smoke test so future work can grow in a structured workspace.

## Setup

1. Ensure you have Python 3.12 or later installed.
2. Create the virtual environment and activate it:

```bash
python -m virtualenv .venv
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
PYTHONPATH=src pytest tests/test_cli_smoke.py -q
```

Once the package is installed in editable mode the `PYTHONPATH` hack is unnecessary (the project config already adds `src` for pytest), so the command becomes the same as shown above.

## CLI usage

After installing the package via `pip install -e .[dev]`, you can run the CLI script:

```
mail-controller poll-once
mail-controller serve
mail-controller recover
```

All commands currently only parse arguments and exit successfully; business logic will follow in later work.
