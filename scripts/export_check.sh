#!/usr/bin/env bash
# Builds the publication folder and verifies it. Argument: private terms file (kept outside the repository).
set -euo pipefail
src="$(cd "$(dirname "$0")/.." && pwd)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
email="171977920+example@users.noreply.github.com"
bash "$src/scripts/export.sh" "$tmp/out" "release" "$email" >/dev/null
bash "$src/scripts/scan.sh" "$tmp/out" "$1" | grep -qx SCAN-CLEAN || { bash "$src/scripts/scan.sh" "$tmp/out" "$1"; exit 1; }
[ "$(git -C "$tmp/out" rev-list --count HEAD)" = 1 ] || { echo "more than one commit"; exit 1; }
[ "$(git -C "$tmp/out" log --format=%ae)" = "$email" ] || { echo "wrong author"; exit 1; }
if git -C "$tmp/out" log --format=%B | grep -qiE 'co-authored|claude|anthropic'; then echo "trailer present"; exit 1; fi
[ ! -e "$tmp/out/GATES.md" ] || { echo "GATES.md exported"; exit 1; }
echo EXPORT-CLEAN
