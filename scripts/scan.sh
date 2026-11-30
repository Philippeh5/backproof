#!/usr/bin/env bash
# Refuses order placement or credentials in the package, and any term listed in the private file given as second argument.
#   scripts/scan.sh [directory] [file with one extended regex per line, kept outside the repository]
set -uo pipefail
cd "${1:-$(dirname "$0")/..}"
terms="${2:-}"
files() { if [ -d .git ]; then git ls-files --cached --others --exclude-standard; else find . -type f | sed 's|^\./||'; fi | grep -v '^scripts/scan\.sh$'; }
bad=0
files | grep '^src/' | tr '\n' '\0' | xargs -0 grep -nIiE 'ccxt|create_order|new_order|api[_-]?key|apikey|secret|private[_-]?key|/api/v3/order' && bad=1
if [ -n "$terms" ]; then
  files | tr '\n' '\0' | xargs -0 grep -nIiE -f "$terms" | grep -v 'github\.com/[A-Za-z0-9-]*/backproof' && bad=1
fi
[ "$bad" = 0 ] && echo SCAN-CLEAN
