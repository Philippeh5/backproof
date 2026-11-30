#!/usr/bin/env bash
# Prepares one new commit on top of the public repository. Nothing is pushed: review, then `git -C DEST push`.
#   scripts/publish_update.sh DEST REPOSITORY "Author" "author@users.noreply.github.com" "Message in English"
set -euo pipefail
src="$(cd "$(dirname "$0")/.." && pwd)"
dest="$1"
git clone -q "$2" "$dest"
git -C "$dest" rm -rq .
git -C "$src" archive HEAD | tar -x -C "$dest"
git -C "$dest" add -A
git -C "$dest" -c user.name="$3" -c user.email="$4" commit -qm "$5"
git -C "$dest" diff --stat HEAD~1 | tail -1
