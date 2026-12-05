#!/usr/bin/env bash
# Rebuilds the workspace of docs/essais-notes-trading.md and runs everything in it. Public candles only; no key, no order.
#   bash docs/essais/run.sh WORKSPACE_DIR
# Needs the network once (Binance public daily candles, a fixed period so that the numbers can be reproduced); the data is not committed.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
ws="${1:?give a workspace directory}"
bp() { "${BACKPROOF:-backproof}" --dir "$ws" "$@"; }

bp init "$ws" >/dev/null
cp "$here/strategies.py" "$ws/strategies/essais.py"
bp download-data BTC/USDT ETH/USDT --timeframes 1d --timerange 20180101-20261201 >/dev/null
rm -f "$ws/results/trials.json"   # a fresh count of trials

# the validation battery on both real markets and on the negative control; `optimize` first, so that its trials are counted
for symbol in BTCUSDT ETHUSDT DEMO_A; do
  bp optimize -s MLFilteredDonchian --symbol "$symbol" --json > "$ws/results/optimize_ml_$symbol.json"
done

for symbol in BTCUSDT ETHUSDT DEMO_A; do
  chosen=$("${PYTHON:-python3}" -c "import json,sys; print(json.load(open(sys.argv[1]))['top'][0]['params']['threshold'])" "$ws/results/optimize_ml_$symbol.json")
  # exit code 1 means "rejected", which is an answer, not a failure of this script
  bp validate -s MLFilteredDonchian --symbol "$symbol" --param "threshold=$chosen" > "$ws/results/verdict_ml_$symbol.md" || true
  bp validate -s VolTargetDonchian --symbol "$symbol" > "$ws/results/verdict_voltarget_$symbol.md" || true
  bp validate -s Donchian --symbol "$symbol" > "$ws/results/verdict_donchian_$symbol.md" || true
done

# the numbers of both strategies (after the searches above, so that their trials are counted), on two real markets and the two synthetic ones that have no edge by construction
"${PYTHON:-python3}" "$here/analyse.py" "$ws" > "$ws/results/analyse.txt"
