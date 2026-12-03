---
name: backproof
description: Backtest trading strategies and try to prove the results wrong (look-ahead, costs, luck, overfitting), price options, test pairs, Value at Risk and market regimes, with the `backproof` command line. Use for strategy research and for checking someone's backtest. Never places orders.
---

# backproof for agents

Always pass `--json`. Point to the user directory with `--dir PATH` or `BACKPROOF_DIR`. No command you run should prompt: never run `setup` (it asks for keys) or `build-strategy` without `--preset`; use the files and options below.

Exit codes: `0` done · `1` `validate` rejected the strategy (the JSON says which checks) · `2` fix the call (message in `error`) ·
`3` unexpected error, usually inside a strategy file.

| Goal | Command |
|---|---|
| Set up | `backproof init DIR` (synthetic demo data: `DEMO_A`, `DEMO_B`, `DEMO_C`; download real data before drawing any conclusion) |
| Discover | `backproof list-strategies`, `backproof list-data`, `backproof COMMAND --help` |
| Write a strategy | `backproof new-strategy MyIdea`, then edit `strategies/myidea.py`; **without code**: a file `strategies/MyIdea.rules.json` (docs/no-code.md) or `build-strategy MyIdea --preset rsi_dip` |
| Check the installation | `backproof doctor` (names of keys that are set, never their values) |
| Data | `backproof download-data --exchange kraken --pairs BTC/USD --timeframes 1h --days 90` (`list-exchanges`, `list-pairs`), or drop a CSV (date,open,high,low,close,volume) in `data/`; `BTCUSDT` still means Binance spot |
| Backtest, compare | `backproof backtest -s MyIdea --param lookback=30`, `backproof compare -s A B` |
| Several pairs | `backtest -s X --pairs A/B C/D --timeframe 1h --max-open-trades 2 --stake-amount 100` (check it with `validate -s X --pairs ...`; see docs/backtesting.md) |
| Search settings and exits | `backproof hyperopt -s X --pairs A/B C/D --epochs 200` (a part of the period is kept out; read the unseen column) |
| A strategy that retrains a model | `-s AdaptiveModel` (docs/ai.md); it works in `backtest`, `validate`, `--pairs`, `hyperopt`, `paper` |
| Position size, trees, frontier, Kalman | `kelly`, `tree`, `frontier`, `kalman` |
| Run forward without orders | `backproof paper -s X --pairs A/B --stake-amount 100 --since 20261201` (never sends an order) |
| **Check a result** | `backproof validate -s MyIdea` |
| Write a command from the strategy and settings | `backproof form backtest -s X --print` (`form trade` only with `--print`) |
| How fragile it is | `backproof stress -s MyIdea` (nearby settings, order of trades, regimes; no verdict) |
| Search parameters | `backproof optimize -s MyIdea`, `backproof walk-forward -s MyIdea` |
| Intraday | `download-data X --interval 1h` (file `X-1h`), `--detail X-1m` on `backtest` and `validate` to replay stops |
| Models | `backproof ml --models ridge logistic` (walk-forward, purged); a p-value above 5% means no timing skill shown |
| Choice among variants | `overfit -s X` (probability of overfitting; read it with the share of splits that then lose: `validate` fails only when both are high) |
| Model stability | `ml-cv` (purged cross-validation; not a trading simulation) |
| Several markets | `backtest -s X --symbols A B C`, `validate` (seven checks apply, `fill_detail` is n/a), `optimize`, `walk-forward`, `overfit` the same; no stops |
| Tools | `price`, `iv`, `surface`, `hedge`, `garch`, `pairs A B`, `cointegration A B`, `portfolio A B C`, `var`, `regimes` |
| Reports again | `backproof list-reports`, `backproof show-report NAME` |
| Do the entries carry information? | `backproof signal-test -s X --pairs A/B --horizon 5` |
| Is a strategy stable whatever the start? | `backproof recursive-analysis -s X --pairs A/B` |
| Web page | `backproof web` (this machine only; do not start it unless asked; never with `--allow-keys`) |

Reports are written to `DIR/results/` (JSON, Markdown, PNG).

## Behaviour worth knowing

- After a stop or target the engine stays flat until `on_bar` returns a different value than before.
- `--detail` must be finer data from the same source, covering 90% of the bars and reproducing their high and low; anything
  else is refused.
- Windows count bars, not days. `walk-forward` leaves out the latest bars that do not fill a window and reports `unused_bars`.
- `--end` includes that day in analyses, and stops before it in `download-data`.
- Markets compared bar by bar need the same bar length.
- Settings in `backproof.json` outside their range are refused.
- `calmar`, `win_rate` and `profit_factor` are `null` when they have no meaning.
- A Sortino ratio of 0.00 can also mean that no bar lost money.
- `download-data` merges with an existing file; it never shortens it.
- A run with non-default dates, parameters or costs writes its own report file (a short code is appended).
- Raise `ValueError` in `setup()` for parameter values that make no sense, so that searches skip them.

## Keys

- Keys are in the user's `.env` file. **Never read, print, copy or write it**, and never put a key in `backproof.json` (it is refused).
- Public candles need no key; do not ask for one. Never run `backproof trade` (in any mode, even the sandbox), never run anything that spends money or places an order, and do not look for
  a way around it: starting trades belongs to the owner of the keys, at a terminal.

## Rules when working for a user

- Strategy files are Python and are **executed** when loaded: read a file you did not write before loading it.
- Report the verdict of `validate` with the backtest figure, never the figure alone. "Not rejected" is not "profitable".
- Do not tune a strategy until `validate` passes and then present it as tested: every retry uses the unseen data. Say how many
  variants were tried.
- Short positions ignore borrowing and funding costs; fills are at the open of the next bar (except `pairs` and `portfolio`, which trade at the close that gave the signal).
- A `rejected` verdict does not prove there is no edge: the battery also rejects some real effects.
- `random_timing` warns, instead of judging, when a rule repeats so exactly that shifted copies cannot differ enough.
- `regimes` returns `collapsed: true` and no current probability when the fit is meaningless. Mention it when it matters.
