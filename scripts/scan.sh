#!/usr/bin/env bash
# Refuses order placement and credentials in the package, and any term listed in the private file given as second argument.
#   scripts/scan.sh [directory] [file with one extended regex per line, kept outside the repository]
# Since 0.11 the package reads public candles through the ccxt library and keys of the user from a .env file (decision of the owner,
# 2026-12-01), so those words are allowed in the few files whose job that is; placing orders is allowed only in src/backproof/venues/binance_spot.py (owner's choice 2026-12-02: Binance spot adapter, sandbox by default).
set -uo pipefail
cd "${1:-$(dirname "$0")/..}"
terms="${2:-}"
files() { if [ -d .git ]; then git ls-files --cached --others --exclude-standard; else find . -type f | sed 's|^\./||'; fi | grep -v '^scripts/scan\.sh$'; }
bad=0
files | grep '^src/' | grep -v '^src/backproof/venues/binance_spot\.py$' | tr '\n' '\0' | xargs -0 grep -nIiE 'create_order|new_order|createOrder|placeOrder|/api/v3/order|/fapi/v1/order|private[_-]?key' && bad=1
files | grep '^src/' | grep -vE '^src/backproof/(env\.py|workspace\.py|wizard\.py|webui/wizard\.js|venues/binance_spot\.py|providers/(__init__|coingecko|twelvedata|exchanges|binance)\.py)$' | tr '\n' '\0' |
  xargs -0 grep -nIiE 'ccxt|api[_-]?key|apikey|secret' && bad=1
# a key-looking value, or a .env file, anywhere in what would be published
files | grep -E '(^|/)\.env$|\.pem$|id_rsa' && bad=1
files | grep -vE '^tests/' | tr '\n' '\0' | xargs -0 grep -nIE '(KEY|SECRET|TOKEN|PASSWORD)[A-Z_]*[[:space:]]*[=:][[:space:]]*["'\'']?[A-Za-z0-9/_+-]{20,}' && bad=1
if [ -n "$terms" ]; then
  files | tr '\n' '\0' | xargs -0 grep -nIiE -f "$terms" | grep -v 'github\.com/[A-Za-z0-9-]*/backproof' && bad=1
fi
[ "$bad" = 0 ] && echo SCAN-CLEAN
