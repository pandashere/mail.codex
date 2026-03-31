# Mail Controller

Mail Controller is an outbound-only Codex control plane that accepts structured email commands, enforces a single active execution, and sends structured completion or fallback reports back through SMTP.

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

## Targeted checks

The CLI smoke test verifies that the required operational subcommands exist:

```bash
pytest tests/test_cli_smoke.py -q
```

The end-to-end acceptance test covers run/query behavior and quoted-command rejection through the service harness:

```bash
pytest tests/test_e2e_mail_flow.py -q
```

For operational setup, required environment, and recovery workflow, see:

- `docs/operations/email-setup.md`

Provider-specific `.env` templates live under:

- `docs/operations/providers/`

Recommended with the current implementation:

- `qq-mail.env.example`
- `netease-163.env.example`
- `netease-126.env.example`
- `gmail.env.example`
- `yahoo.env.example`

Reference-only templates:

- `outlook.env.example`
- `icloud.env.example`

The current service uses `SMTP_SSL`, so providers that expect `587 + STARTTLS` are documented, but not the best first choice without a small SMTP transport change.

## CLI usage

After installing the package via `pip install -e .[dev]`, you can run:

```
mail-controller poll-once
mail-controller serve --interval-seconds 30
mail-controller recover
```

- `poll-once` processes a single IMAP batch and drains any completed executions.
- `serve` loops over poll-and-drain using the configured or explicit interval.
- `recover` asks the controller to reconcile or clear a lost/stale lock.
