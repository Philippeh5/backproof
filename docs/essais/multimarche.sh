#!/usr/bin/env bash
# The trials of docs/essais-notes-trading.md on seven markets: BTC, ETH, SOL, BNB, XRP, ADA, LINK (Binance public daily candles, fixed period).
#   bash docs/essais/multimarche.sh WORKSPACE_DIR
# Public candles only; no key, no order. The data is not committed.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
ws="${1:?give a workspace directory}"
bp() { "${BACKPROOF:-backproof}" --dir "$ws" "$@"; }
markets="BTCUSDT ETHUSDT SOLUSDT BNBUSDT XRPUSDT ADAUSDT LINKUSDT"

bp init "$ws" >/dev/null
cp "$here/strategies.py" "$ws/strategies/essais.py"
bp download-data BTC/USDT ETH/USDT SOL/USDT BNB/USDT XRP/USDT ADA/USDT LINK/USDT --timeframes 1d --timerange 20180101-20261201 >/dev/null
rm -f "$ws/results/trials.json"   # a fresh count of trials: 7 thresholds on each of the 7 markets

for symbol in $markets; do
  bp optimize -s MLFilteredDonchian --symbol "$symbol" --json > "$ws/results/optimize_ml_$symbol.json"
done
for symbol in $markets; do
  chosen=$("${PYTHON:-python3}" -c "import json,sys; print(json.load(open(sys.argv[1]))['top'][0]['params']['threshold'])" "$ws/results/optimize_ml_$symbol.json")
  # exit code 1 means "rejected", which is an answer, not a failure of this script
  bp validate -s MLFilteredDonchian --symbol "$symbol" --param "threshold=$chosen" > "$ws/results/verdict_ml_$symbol.md" || true
  bp validate -s VolTargetDonchian --symbol "$symbol" > "$ws/results/verdict_voltarget_$symbol.md" || true
  bp validate -s Donchian --symbol "$symbol" > "$ws/results/verdict_donchian_$symbol.md" || true
done

"${PYTHON:-python3}" "$here/multimarche.py" "$ws"
