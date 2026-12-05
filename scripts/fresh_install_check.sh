#!/usr/bin/env bash
# Installs the package as a stranger would and runs every offline command from an empty HOME, away from the sources.
set -euo pipefail
src="$(cd "$(dirname "$0")/.." && pwd)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
git -C "$src" ls-files -z --cached --others --exclude-standard | (cd "$src" && xargs -0 tar -cf -) | { mkdir -p "$tmp/src"; tar -xf - -C "$tmp/src"; }
python3 -m venv "$tmp/venv"
"$tmp/venv/bin/pip" install -q "$tmp/src"
mkdir -p "$tmp/home" && cd "$tmp/home"
bp() { env -i HOME="$tmp/home" PATH="$tmp/venv/bin:/usr/bin:/bin" backproof "$@"; }
bp init work >/dev/null
sed -i.bak 's/"random_runs": 300/"random_runs": 40/; s/"perturbations": 200/"perturbations": 20/' work/backproof.json
bp --dir work build-strategy MyDip --preset rsi_dip --json >/dev/null || { echo "FAILED: build-strategy"; exit 1; }   # the path of the README, offline
for cmd in "backtest -s MyDip" "signal-test -s SmaCross --runs 100" "explain sharpe" "glossary" "show-config" "list-strategies" "list-data" "backtest -s SmaCross" "compare -s SmaCross Momentum" "optimize -s Momentum" \
  "walk-forward -s Momentum" "price --spot 100 --strike 100 --days 30 --vol 0.5" "iv --premium 8 --spot 100 --strike 100 --days 365" \
  "surface" "pairs DEMO_B DEMO_A" "var" "regimes" "skill" "new-strategy MyIdea" "ml --models ridge logistic" "backtest -s DipBuyer" "overfit -s Momentum --blocks 8" "ml-cv --models ridge" \
  "cointegration DEMO_A DEMO_B" "portfolio DEMO_A DEMO_B DEMO_C" "garch" "hedge --scenarios 500" "stress -s SmaCross" \
  "backtest -s CrossMomentum --symbols DEMO_A DEMO_B DEMO_C" "optimize -s CrossMomentum --symbols DEMO_A DEMO_B" \
  "walk-forward -s CrossMomentum --symbols DEMO_A DEMO_B" "overfit -s CrossMomentum --symbols DEMO_A DEMO_B --blocks 8"; do
  bp --dir work $cmd --json | python3 -c 'import json,sys; json.load(sys.stdin)' || { echo "FAILED: $cmd"; exit 1; }
done
code=0; bp --dir work validate -s MyDip --quick --json >/dev/null 2>&1 || code=$?
[ "$code" = 0 ] || [ "$code" = 1 ] || { echo "FAILED: validate MyDip ($code)"; exit 1; }
code=0; bp --dir work validate -s MyIdea --json >/dev/null || code=$?
[ "$code" = 0 ] || [ "$code" = 1 ] || { echo "FAILED: validate ($code)"; exit 1; }
env -i HOME="$tmp/home" PATH="$tmp/venv/bin:/usr/bin:/bin" backproof --dir work web --port 8797 >/dev/null 2>&1 & web=$!
ok=0; for _ in $(seq 1 60); do curl -sf -m 5 http://127.0.0.1:8797/app.js >/dev/null && { ok=1; break; }; sleep 1; done
kill "$web"
[ "$ok" = 1 ] || { echo "FAILED: web page not served from the installed package"; exit 1; }
echo FRESH-INSTALL-OK
