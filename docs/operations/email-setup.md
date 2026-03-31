# Mail Controller Email Setup

## Required environment

- `MAIL_CONTROLLER_SHARED_SECRET`
- `MAIL_CONTROLLER_IMAP_HOST`
- `MAIL_CONTROLLER_IMAP_PORT`
- `MAIL_CONTROLLER_IMAP_USER`
- `MAIL_CONTROLLER_IMAP_PASSWORD`
- `MAIL_CONTROLLER_SMTP_HOST`
- `MAIL_CONTROLLER_SMTP_PORT`
- `MAIL_CONTROLLER_SMTP_USER`
- `MAIL_CONTROLLER_SMTP_PASSWORD`
- `MAIL_CONTROLLER_STATE_DB`

## Safe recovery workflow

1. Send `[codex-command]` with `cmd: status`.
2. If lock is `lost`, send `cmd: recover`.
3. Only after recover succeeds, send `force-run` or `force-resume`.
