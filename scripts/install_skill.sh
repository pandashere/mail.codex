#!/usr/bin/env bash
set -euo pipefail
TARGET_DIR="${CODEX_HOME:-$HOME/.codex}/skills/mail-controller-execution"
mkdir -p "$TARGET_DIR"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
SKILL_SOURCE="$SCRIPT_DIR/../skills/mail-controller-execution/SKILL.md"
cp "$SKILL_SOURCE" "$TARGET_DIR/SKILL.md"
