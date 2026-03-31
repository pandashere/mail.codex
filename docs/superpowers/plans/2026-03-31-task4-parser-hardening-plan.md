# Task 4 parser hardening Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Harden the Task 4 parser to reject blank `task`/`cwd`/`session` fields and to ignore common signatures while still flagging earlier suffix lines.

**Architecture:** Keep parsing centralized in `parser.py`, validate whitespace-only metadata at normalization time, and extend the prompt-suffix scan to skip signature lines while still inspecting earlier suffix tokens. Tests exercise edge cases and regression guards.

**Tech Stack:** Python 3.11, pytest in `.venv/bin/python`.

---

### Task 1: Write failing regression tests

**Files:**
- Modify: `/home/zhaochen/mail.codex/.worktrees/mail-controller-v1/tests/test_parser.py`

- [ ] **Step 1: Add a regression test for blank optional fields**

```python
payload = (
    "[codex-command]\n"
    "request-id: req-blank\n"
    "cmd: status\n"
    "task:    \n"
    "token: s3cr3t\n"
    "[/codex-command]\n"
)
with pytest.raises(ParseError):
    parse_email_command(... same params ...)
```

- [ ] **Step 2: Add regressions confirming the prompt suffix guard skips a signature line but still rejects a prior suffix**

```python
"prompt:\n"
"status\n"
"session: sess-99\n"
"Sent from my iPhone\n"

[codex-command]
```
assert ParseError when session line present before signature, and accept when only the signature remains.

- [ ] **Step 3: Run the new tests to verify they fail**

```
.venv/bin/python -m pytest tests/test_parser.py -k blank_optional_field -q
```
Expected: failure because the parser still treats blank metadata as absent and doesn’t skip signature lines.

### Task 2: Implement parser hardening

**Files:**
- Modify: `/home/zhaochen/mail.codex/.worktrees/mail-controller-v1/src/mail_controller/parser.py`

- [ ] **Step 1: Update `_optional_field`**

```python
if name in {"task", "cwd", "session"}:
    normalized = value.strip()
    if not normalized:
        raise ParseError(f"{name} is required")
```

- [ ] **Step 2: Enhance `_reject_prompt_suffix`**

```python
signature_re = re.compile(r"^sent (from|with) my .+", re.I)

if _is_signature_line(line):
    index -= 1
    continue
```

keep skipping blank/quoted lines and raise `ParseError` for `_PROMPT_SUFFIX_FIELDS`.

- [ ] **Step 3: Run `python -m pytest tests/test_parser.py -q` locally to confirm all tests pass**

### Task 3: Final verification and commit

**Files:**
- Modify: `/home/zhaochen/mail.codex/.worktrees/mail-controller-v1/docs/superpowers/specs/2026-03-31-task4-parser-hardening-design.md`
- Modify: `/home/zhaochen/mail.codex/.worktrees/mail-controller-v1/docs/superpowers/plans/2026-03-31-task4-parser-hardening-plan.md`
- Modify: `/home/zhaochen/mail.codex/.worktrees/mail-controller-v1/src/mail_controller/parser.py`
- Modify: `/home/zhaochen/mail.codex/.worktrees/mail-controller-v1/tests/test_parser.py`

- [ ] **Step 1: Run full targeted regression suite**

```
.venv/bin/python -m pytest tests/test_parser.py -q
```
Expected: PASS.

- [ ] **Step 2: Commit all changes**

```
git add docs/superpowers/specs/2026-03-31-task4-parser-hardening-design.md docs/superpowers/plans/2026-03-31-task4-parser-hardening-plan.md src/mail_controller/parser.py tests/test_parser.py
git commit -m "feat: harden Task 4 parser validation"
```
