#!/usr/bin/env bash
# Prepares the update as it would be pushed and verifies it. Argument: private terms file (kept outside the repository).
set -euo pipefail
src="$(cd "$(dirname "$0")/.." && pwd)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
# the public repository: the `Repository` URL of pyproject.toml (the README no longer has a `git clone` line)
repo="$(sed -n 's/^Repository = "\(https:[^"]*\)".*/\1/p' "$src/pyproject.toml")"
[ -n "$repo" ] || { echo "no Repository URL in pyproject.toml"; exit 1; }
email="171977920+example@users.noreply.github.com"
bash "$src/scripts/publish_update.sh" "$tmp/out" "$repo" "release" "$email" "release check" >/dev/null
bash "$src/scripts/scan.sh" "$tmp/out" "$1" | grep -qx SCAN-CLEAN || { bash "$src/scripts/scan.sh" "$tmp/out" "$1"; exit 1; }
[ "$(git -C "$tmp/out" rev-list --count origin/main..HEAD)" = 1 ] || { echo "expected exactly one new commit"; exit 1; }
[ "$(git -C "$tmp/out" log -1 --format=%ae)" = "$email" ] || { echo "wrong author"; exit 1; }
if git -C "$tmp/out" log origin/main..HEAD --format=%B | grep -qiE 'co-authored|claude|anthropic'; then echo "trailer present"; exit 1; fi
[ ! -e "$tmp/out/GATES.md" ] || { echo "GATES.md would be published"; exit 1; }
echo EXPORT-CLEAN
