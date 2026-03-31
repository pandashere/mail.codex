# Provider Templates

This directory contains copyable `.env` templates for common mailbox providers.

Use the templates like this:

1. Pick the provider file that matches your mailbox.
2. Copy it to a local env file that is not committed.
3. Replace placeholder values.
4. `source` the file before running `mail-controller`.

Directly compatible with the current implementation:

- `qq-mail.env.example`
- `netease-163.env.example`
- `netease-126.env.example`
- `gmail.env.example`
- `yahoo.env.example`

Reference-only templates:

- `outlook.env.example`
- `icloud.env.example`

Reference-only means the host and port values are useful, but the provider usually expects `587 + STARTTLS` while the current service uses `SMTP_SSL`.
