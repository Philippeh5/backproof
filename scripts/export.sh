#!/usr/bin/env bash
# The exact set of files to publish, in a new folder with a single commit.
#   scripts/export.sh DESTINATION "Author Name" "author@users.noreply.github.com"
set -euo pipefail
src="$(cd "$(dirname "$0")/.." && pwd)"
out="$1"
mkdir -p "$out"
[ -z "$(ls -A "$out")" ] || { echo "destination not empty"; exit 1; }
git -C "$src" archive HEAD | tar -x -C "$out"
git -C "$out" init -q -b main
git -C "$out" add -A
git -C "$out" -c user.name="$2" -c user.email="$3" commit -qm "backproof 0.1.0: terminal backtester with a validation battery and quantitative tools"
echo "$out"
