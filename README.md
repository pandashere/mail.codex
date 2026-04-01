# Mail Controller

Mail Controller is an outbound-only Codex control plane that accepts structured email commands, enforces a single active execution, and sends structured completion or fallback reports back through SMTP.

## Requirements

- Python 3.10 or later
- A working `codex` CLI on `PATH`
- A dedicated mailbox with IMAP and SMTP enabled
- A shared secret and an allowlisted sender address

## Quick start

1. Create the virtual environment and install the package:

```bash
python -m venv .venv
source .venv/bin/activate
pip install --upgrade pip setuptools wheel
pip install -e '.[dev]'
```

2. Install the execution skill into Codex:

```bash
./scripts/install_skill.sh
```

3. Pick a provider template under `docs/operations/providers/`, copy it to a local env file, replace the placeholders, then load it:

```bash
cp docs/operations/providers/qq-mail.env.example ~/mail-controller.env
$EDITOR ~/mail-controller.env
source ~/mail-controller.env
```

At minimum you must set:

- `MAIL_CONTROLLER_SHARED_SECRET`
- `MAIL_CONTROLLER_ALLOWED_SENDERS`
- `MAIL_CONTROLLER_IMAP_*`
- `MAIL_CONTROLLER_SMTP_*`

4. Smoke-test one poll cycle, then start the service:

```bash
mail-controller poll-once
mail-controller serve --interval-seconds 30
```

Use `mail-controller recover` only when the controller reports a `lost` lock.

## Sending commands

Every inbound command must use a top-level envelope:

```text
[codex-command]
request-id: req-001
cmd: help
token: <shared-secret>
[/codex-command]
```

Rules:

- The subject must contain the configured prefix, for example `[codex] help`.
- `request-id` must be unique per sender if you want the request treated as new work.
- Reusing the same `request-id` from the same sender replays the previous result instead of starting a second execution.
- Only top-level `[codex-command] ... [/codex-command]` blocks are processed.

First test:

```text
subject: [codex] help

[codex-command]
request-id: req-help-001
cmd: help
token: <shared-secret>
[/codex-command]
```

The service should reply with `[codex] accepted` and a JSON usage summary.

Typical `run` command:

```text
subject: [codex] run

[codex-command]
request-id: req-run-001
cmd: run
task: mail-controller
cwd: /absolute/path/to/repo
token: <shared-secret>
prompt:
Summarize the current repository state.
[/codex-command]
```

## Command surface

Supported remote commands:

- `help`
- `status`
- `list-sessions`
- `list-tasks`
- `switch`
- `run`
- `resume`
- `query`
- `archive-session`
- `interrupt`
- `force-run`
- `force-resume`
- `recover`

Use `help` to retrieve the same list, the required fields, and ready-to-send examples over email.

## Provider templates

Provider-specific `.env` templates live under `docs/operations/providers/`.

Directly compatible with the current implementation:

- `qq-mail.env.example`
- `netease-163.env.example`
- `netease-126.env.example`
- `gmail.env.example`
- `yahoo.env.example`

Reference-only templates:

- `outlook.env.example`
- `icloud.env.example`

The current service uses `SMTP_SSL`, so providers that expect `587 + STARTTLS` are documented as reference templates until SMTP `starttls()` support is added.

## Further docs

- `docs/operations/email-setup.md`
- `docs/operations/providers/README.md`

## Targeted checks

The CLI smoke test verifies that the required operational subcommands exist:

```bash
pytest tests/test_cli_smoke.py -q
```

The end-to-end acceptance test covers run/query behavior and quoted-command rejection through the service harness:

```bash
pytest tests/test_e2e_mail_flow.py -q
```

The command and mail-surface regression tests include the remote `help` usage path:

```bash
pytest tests/test_controller.py tests/test_service_cli.py -q
```
