# Mail Controller Email Setup

## Required environment

- `MAIL_CONTROLLER_SHARED_SECRET`
- `MAIL_CONTROLLER_ALLOWED_SENDERS`
- `MAIL_CONTROLLER_SUBJECT_PREFIX`
- `MAIL_CONTROLLER_IMAP_HOST`
- `MAIL_CONTROLLER_IMAP_PORT`
- `MAIL_CONTROLLER_IMAP_USER`
- `MAIL_CONTROLLER_IMAP_PASSWORD`
- `MAIL_CONTROLLER_IMAP_FOLDER`
- `MAIL_CONTROLLER_SMTP_HOST`
- `MAIL_CONTROLLER_SMTP_PORT`
- `MAIL_CONTROLLER_SMTP_USER`
- `MAIL_CONTROLLER_SMTP_PASSWORD`
- `MAIL_CONTROLLER_SMTP_FROM`
- `MAIL_CONTROLLER_STATE_DB`

Optional but commonly useful:

- `MAIL_CONTROLLER_RUNTIME_DIR`
- `MAIL_CONTROLLER_POLL_INTERVAL_SECONDS`
- `MAIL_CONTROLLER_INTERRUPT_GRACE_SECONDS`
- `MAIL_CONTROLLER_INTERRUPT_HARD_STOP_SECONDS`

## Provider templates

Provider-specific templates are under `docs/operations/providers/`.

Directly compatible with the current implementation:

- `qq-mail.env.example`
- `netease-163.env.example`
- `netease-126.env.example`
- `gmail.env.example`
- `yahoo.env.example`

Reference templates that may need SMTP transport changes first:

- `outlook.env.example`
- `icloud.env.example`

## SMTP compatibility note

The current service opens SMTP with implicit SSL (`SMTP_SSL`). That works well with providers offering port `465`.

Providers that officially prefer `587 + STARTTLS` are still documented, but should be treated as reference templates until the service is extended to support `starttls()`.

## Safe recovery workflow

1. Send `[codex-command]` with `cmd: status`.
2. If lock is `lost`, send `cmd: recover`.
3. Only after recover succeeds, send `force-run` or `force-resume`.
