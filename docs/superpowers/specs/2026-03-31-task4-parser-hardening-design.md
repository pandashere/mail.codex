# Task 4 parser hardening design

## Context
- Task 4 currently reads `task`, `cwd`, and `session` out of the `[codex-command]` block, but blank or whitespace-only values are silently dropped by `_optional_field`. That means a user can accidentally (or maliciously) send an empty identifier and the parser treats it as if no identifier was given.
- `_reject_prompt_suffix` halts when it hits the first non-empty, non-quoted line. Common footers such as “Sent from my iPhone” therefore block further scanning, hiding earlier suffix lines like `session:` or `cwd:` that should still be rejected.

## Requirements
1. If the `task`, `cwd`, or `session` fields are supplied but contain only whitespace, the parser must raise `ParseError` rather than silently ignoring them.
2. The prompt suffix guard should skip trailing blank/quoted lines as well as common signature/footer lines (e.g., “Sent from my …”) but must still detect an earlier top-level `_PROMPT_SUFFIX_FIELDS` line that precedes the ignored footer.
3. Explicit regression tests should cover both behaviors.

## Solution
### Blank optional fields
Extend `_optional_field` so it trims its value and, when the caller is requesting `task`, `cwd`, or `session`, raises `ParseError` if the trimmed string is empty. This keeps normalization and validation next to each other and avoids touching `parse_key_value_block`.

### Prompt suffix guard
Enhance `_reject_prompt_suffix` so its reverse scan ignores trailing blank lines, quoted lines (starting with `>` or `|`), and footer lines whose normalized text matches case-insensitive patterns such as `Sent from my …` or `Sent with …`. The scan should continue until it either finds a recognized suffix line (and rejects) or hits an ordinary user-provided line (and returns successfully).

### Tests
- Add a test that constructs a command where `task:   ` (or similarly `cwd`/`session`) appears and assert that parsing raises `ParseError`.
- Add tests that verify (a) a prompt whose only suspicious tail is a signature like “Sent from my iPhone” is accepted and (b) a prompt with `session:` before such a signature still triggers `ParseError`.

## Testing plan
1. Run `.venv/bin/python -m pytest tests/test_parser.py -q`.
