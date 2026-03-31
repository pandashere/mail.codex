#!/usr/bin/env bash
set -euo pipefail
TARGET_DIR="${CODEX_HOME:-$HOME/.codex}/skills/mail-controller-execution"
mkdir -p "$TARGET_DIR"
cp skills/mail-controller-execution/SKILL.md "$TARGET_DIR/SKILL.md"

