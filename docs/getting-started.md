# Getting started: from nothing to a checked result

About half an hour (`backproof start` gives a first result in a minute). You need Python 3.10 or later and a terminal. Nothing here trades or needs an account.

## 1. Install and look around

```bash
pipx install git+https://github.com/Philippeh5/backproof    # or a virtual environment: a recent Ubuntu/Debian refuses a bare pip install
backproof start                  # five minutes, offline: backtest, quick validation, what to do next
cd my_research
backproof doctor
```

`start` (which runs `init` for you) creates a directory with demo data (made up, not real prices), example strategies and `backproof.json`, the file of settings. `doctor` says what is installed and what is missing.

## 2. Your settings and real prices

```bash
backproof setup
```

It asks the exchange, the pairs (for example `BTC/USDT ETH/USDT`), the bar length, the money per trade, the number of open trades and the fee; it can download a year of candles for you and create a first strategy.
Prefer a page? `backproof web` does the same in your browser (*Start*). Steps 2, 5 and 6 need real candles (network); steps 1, 3 and 4 work offline.

## 3. A strategy without code

```bash
backproof build-strategy MyDip --preset rsi_dip
```

This saves `strategies/MyDip.rules.json`: buy when the RSI is low inside an uptrend, leave when it is high, with a stop loss. Open it, change a number, or make your own with `backproof build-strategy` (questions) or the *Build a strategy* page.
Writing Python instead? See [strategies.md](strategies.md); a Freqtrade strategy runs too ([freqtrade-strategies.md](freqtrade-strategies.md)).

## 4. Backtest, then try to break it

```bash
backproof backtest -s MyDip            # one market, the demo data: works offline
backproof validate -s MyDip            # tries to break the result (about a minute; progress is shown)
backproof form backtest -s MyDip       # asks what you did not say, prints the command, runs it
```

On the demo data these run offline: `MyDip`'s stop loss is applied by the one-market engine too. With real prices (after step 2 or
`backproof download-data BTC/USDT`) the multi-pair engine runs several pairs with a limit of open trades:

```bash
backproof validate -s MyDip --pairs BTC/USDT
```

(`--pairs` takes pairs such as `BTC/USDT` with downloaded candles; a demo file such as `DEMO_A` is a market for `--symbol`, not a pair.)
Read the verdict of `validate` before the profit. *Rejected* names the checks that failed; *Not rejected* does not promise anything. The report is in `results/` and in the page (*Results*).

## 5. Improve it honestly

```bash
backproof hyperopt -s MyDip --pairs BTC/USDT --epochs 100
```

The search keeps the last 30% of the data out and shows how the best candidates did on it. A good result there matters more than the best result on the data it was tuned on. The best settings are saved and used by the next runs
(`--disable-param-export` to not save them).

## 6. Forward, then (maybe) real

```bash
backproof paper -s MyDip --pairs BTC/USDT --stake-amount 100
```

`paper` runs the strategy forward on new candles and sends nothing. Trading on an exchange (`backproof trade`, test network first) is described in [live-trading.md](live-trading.md): do it only after weeks of paper trading, with keys that cannot withdraw and an amount you can lose.
