#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
.venv/bin/backproof init "$tmp" >/dev/null
code=0; out="$(.venv/bin/backproof --dir "$tmp" validate -s Cheater --json)" || code=$?
[ "$code" = 1 ] || { echo "cheater exit code $code"; exit 1; }
echo "$out" | grep -q '"failed": \["causality"\]' || { echo "cheater not flagged by causality"; exit 1; }
out="$(.venv/bin/backproof --dir "$tmp" validate -s Momentum --json)" || true
echo "$out" | python3 -c 'import json,sys; c=json.load(sys.stdin)["checks"][0]; assert c["status"]=="pass", c'
echo CHEATER-FLAGGED
