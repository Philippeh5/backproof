# backproof

[![tests](https://github.com/Philippeh5/backproof/actions/workflows/tests.yml/badge.svg)](https://github.com/Philippeh5/backproof/actions/workflows/tests.yml)

**Backtest a trading strategy in the terminal, then try hard to prove the result wrong.**

Most backtests look good. `backproof validate` looks for the usual reasons why: a peek at future data, costs, luck, a parameter
search that fitted the past. It is a research tool: it uses public data, needs no account or key, and places no order unless you run `trade` yourself with your own keys (see below).

## Quick start (5 minutes, offline)

```bash
pipx install git+https://github.com/Philippeh5/backproof     # Python 3.10 or later; or: python -m venv .venv && .venv/bin/pip install git+https://github.com/Philippeh5/backproof
backproof start                                              # a backtest, a quick validation, what the verdict means, what to do next (about 15 seconds)
```

`start` creates `my_research/` with demo data (invented, not a market) and example strategies, backtests `SmaCross`, tries to break the
result and prints the verdict in plain words. Expect a **REJECTED** verdict on the demo: that is a normal result and the tool doing its job.
A recent Ubuntu or Debian refuses a bare `pip install` outside a virtual environment: that is why `pipx` or `venv`.

**Which command when?**

| I want to... | Command |
|---|---|
| see that everything works | `backproof doctor` |
| try an idea without code | `backproof build-strategy MyDip --preset rsi_dip` (or questions: no name, no `--preset`) |
| run it on past prices | `backproof backtest -s MyDip` |
| know whether to believe the result | `backproof validate -s MyDip` (about a minute; `--quick` for a first look) |
| see where it breaks | `backproof stress -s MyDip` |
| understand a word of the output | `backproof explain sharpe`, `backproof glossary`, [docs/lire-un-verdict.md](docs/lire-un-verdict.md) |
| use real prices | `backproof download-data BTC/USDT ETH/USDT --start 2019-01-01`, then `--symbol BTCUSDT` |
| the same in a browser | `backproof web` (*Start*, *Build a strategy*, *Run*, *Guide*; it never starts a trade) |
| be asked the questions | `backproof setup`, `backproof form backtest` |

Everything above works offline with the demo data (`DEMO_A`, `DEMO_B`, a made-up option chain): it is generated on your machine, is announced as demonstration data in every output, and is not market data. For real prices:

```bash
backproof download-data BTCUSDT ETHUSDT --start 2019-01-01   # Binance public data, no account
backproof backtest -s SmaCross --symbol BTCUSDT
backproof download-options && backproof surface --file deribit_btc_options.csv
```

## Documentation

| Page | What it covers |
|---|---|
| [docs/getting-started.md](docs/getting-started.md) | From nothing to a checked result in half an hour |
| [docs/no-code.md](docs/no-code.md) | Strategies without code: indicators, conditions, the rules file, examples |
| [docs/backtesting.md](docs/backtesting.md) | Backtests on several pairs: exits, fills, protections, slots |
| [docs/lire-un-verdict.md](docs/lire-un-verdict.md) | A `validate` output line by line, and the words (Sharpe, drawdown, out of sample, deflated Sharpe, gates...) |
| [docs/validation.md](docs/validation.md) | The eight checks, the five gates, the trial count, the optional slippage model, how to read the verdict |
| [docs/essais-notes-trading.md](docs/essais-notes-trading.md) | Two ideas from trading notes (volatility targeting, an ML filter) run honestly, with their negative results |
| [docs/hyperopt.md](docs/hyperopt.md) | Searching settings honestly: spaces, losses, data kept out |
| [docs/data.md](docs/data.md) | Downloading candles, formats, keys in `.env` |
| [docs/forms.md](docs/forms.md) | One form for backtest, validate, hyperopt, trade and ai |
| [docs/freqtrade-strategies.md](docs/freqtrade-strategies.md) | Running strategies written for Freqtrade, callbacks, pairlists, protections |
| [docs/freqtrade-parity.md](docs/freqtrade-parity.md) | What is the same as Freqtrade, what differs, what is missing |
| [docs/live-trading.md](docs/live-trading.md) | Paper and live trading on Binance spot, Telegram, safety |
| [docs/ai.md](docs/ai.md), [docs/stress.md](docs/stress.md), [docs/strategies.md](docs/strategies.md) | Models that retrain, fragility tests, writing strategies in Python |

## What validate does

| Check | Question | Fails when |
|---|---|---|
| `causality` | Does any decision depend on later data? | removing or altering the future changes the past, or two runs differ |
| `costs` | Does the profit survive trading costs? | it disappears when fees and slippage double |
| `fill_detail` | Does it rely on guessing what happened inside a bar? | profit or loss depends on whether the stop or the target came first, and finer data (if given) lands on the loss side |
| `random_timing` | Is the timing better than luck? | the same positions shifted in time often do as well |
| `perturbed_prices` | Is it tied to one exact price history? | small noise often turns the Sharpe ratio negative |
| `out_of_sample` | What happened in the later part of the data? | no positive risk-adjusted return |
| `deflated_sharpe` | How much is left after counting the variants tried? | the best of that many unskilled variants could look as good |
| `overfitting` | Does the best variant stay good on data that did not pick it? | it usually ranks in the lower half there and often loses money |

The exit code is `1` when any check fails, so it can gate a pipeline. Under the verdict, five plain gates (at least 50 trades, ahead of buying and holding after costs, positive after the split, return at least twice the worst drawdown, enough years of history) each get their own pass or fail; they do not change the verdict. Below them, the interval of the Sharpe ratio, the years needed to tell it from 0, and alpha and beta against the asset. `optimize` and `hyperopt` count the combinations they try, and `validate` deflates the Sharpe ratio by that count. Details and limits: [docs/validation.md](docs/validation.md).

A strategy that reads tomorrow's price is shipped as an example. On the demo data:

**Validation of Cheater on DEMO_A**, 2019-01-01 to 2025-11-04, parameters none

| Check | Result | What was found |
|---|---|---|
| causality | FAIL | LOOK-AHEAD: the decision of 2020-05-14 changes when later data is removed |
| costs | SKIP | figures are meaningless while the strategy fails the causality check |
| fill_detail | SKIP | figures are meaningless while the strategy fails the causality check |
| random_timing | SKIP | figures are meaningless while the strategy fails the causality check |
| perturbed_prices | SKIP | figures are meaningless while the strategy fails the causality check |
| out_of_sample | SKIP | figures are meaningless while the strategy fails the causality check |
| deflated_sharpe | SKIP | figures are meaningless while the strategy fails the causality check |
| overfitting | SKIP | figures are meaningless while the strategy fails the causality check |

**Verdict: REJECTED** (failed: causality)

A classic moving-average crossover, profitable over the whole demo history, does not survive either:

**Validation of SmaCross on DEMO_A**, 2019-01-01 to 2025-11-04, parameters {'fast': 20, 'slow': 100}

| Check | Result | What was found |
|---|---|---|
| causality | PASS | decisions never depended on later data (8 cut points, data removed and altered) |
| costs | PASS | still profitable with doubled costs (+34.6%, +41.3% as configured) |
| fill_detail | N/A | no stop or target: nothing depends on the order of prices inside a bar |
| random_timing | FAIL | 10.3% of random timings do as well (Sharpe 0.33, random median -0.05) |
| perturbed_prices | PASS | Sharpe stays positive on 100% of 200 noisy histories (median 0.40, 5% worst 0.13) |
| out_of_sample | FAIL | from 2023-10-17: no positive risk-adjusted return (Sharpe -0.42 against -1.20 for buying and holding) |
| deflated_sharpe | FAIL | 66.2% probability of beating what luck gives over 20 combination(s), before 2023-10-17 |
| overfitting | FAIL | the variant chosen on half the data ranks in the lower half of the other in 60% of 924 splits, and loses money there in 31% (20 variants) |

**Verdict: REJECTED** (failed: random_timing, out_of_sample, deflated_sharpe, overfitting)

**Not being rejected does not show that a strategy will make money.** It only means these particular tests did not break it.
`validate` runs the strategy several hundred times: allow about a minute on 2,500 daily bars, more for several markets, and
several minutes on a few years of hourly bars.

## Data from exchanges

```bash
backproof download-data --exchange kraken --pairs BTC/USD ETH/USD --timeframes 1h 1d --days 90
backproof list-pairs --exchange binance --quote USDT
```

Pairs, bar lengths, a period or a pattern such as `".*/USDT"`, for Binance and about a hundred other exchanges
(`pip install 'backproof[exchanges]'`), and CoinGecko with your own paid key in a `.env` file. Updates continue from the last candle,
files are never shortened, and no key is needed for public candles. See [docs/data.md](docs/data.md) and, for how this relates to
Freqtrade, [docs/freqtrade-parity.md](docs/freqtrade-parity.md).

## Several pairs, like Freqtrade

```bash
backproof backtest -s SmaCross --pairs BTC/USDT ETH/USDT SOL/USDT --timeframe 1d --max-open-trades 2 --stake-amount 1000 --timerange 20220101-
```

One strategy on several pairs with a limit of open trades and a stake per trade; a strategy may set `stoploss`, `minimal_roi` and
`trailing_stop`. The rules, bar by bar, are in [docs/backtesting.md](docs/backtesting.md). `backproof validate -s SmaCross --pairs ...` runs the same eight checks on the whole account.

```bash
backproof hyperopt -s SmaCross --pairs BTC/USDT ETH/USDT SOL/USDT --epochs 200 --spaces buy roi stoploss
```

`hyperopt` searches the settings and the exits (targets, stop, trailing stop) of a strategy on those pairs, keeps the later part of
the period out of the search, and tells how many candidates were tried: [docs/hyperopt.md](docs/hyperopt.md).

## More tools

```bash
backproof kelly --win-rate 0.55 --odds 1.2             # fraction of the account to risk, for a bet, a strategy (-s) or an asset
backproof tree --spot 100 --strike 110 --days 365 --vol 0.2 --rate 0.05 --type put --style american
backproof frontier BTCUSDT ETHUSDT SOLUSDT             # minimum-variance and maximum-Sharpe portfolios, in hindsight
backproof kalman ETHUSDT BTCUSDT                       # a hedge ratio that moves slowly
backproof paper -s SmaCross --pairs BTC/USDT ETH/USDT --timeframe 1h --stake-amount 100 --since 20261201
```

`kalman` estimates `y = beta x + alpha` on log prices with a Kalman filter: beta and alpha follow random walks (the intercept ten times
slower than `--process` allows beta), the measurement noise comes from a regression on the first fifth of the data, and each value uses data up to its date.
`paper` runs a strategy forward on real candles and sends no order anywhere. `trade` sends orders to Binance spot, in its sandbox by default;
real money needs `--live`; the settings are those of Freqtrade. **Trading is risky and you can lose everything you put in; this software comes with no warranty, and
it has been tried only against a simulated exchange.** Read [docs/live-trading.md](docs/live-trading.md) first.

## Freqtrade strategies
A strategy written for Freqtrade (`populate_indicators`, `enter_long`...) runs unchanged in the multi-pair modes: [docs/freqtrade-strategies.md](docs/freqtrade-strategies.md).

## One form for backtest, hyperopt, trade and ai
`backproof form hyperopt -s SmaCross` asks the open fields (pairs, bar length, period, stake...) with the default of the strategy or of `backproof.json`
in brackets, then prints and runs the command. The web page has the same form. See [docs/forms.md](docs/forms.md).

## How fragile is it?

```bash
backproof stress -s SmaCross       # nearby settings, order of the trades, calm and turbulent markets
```

It reports win rate and profit factor of the closed trades, what happens when each setting moves a little, how deep the
drawdown could have been with the same trades in another order, and the result in each market regime. It gives no verdict and
none of its figures was calibrated as a test: see [docs/stress.md](docs/stress.md).

## Intraday data, stops and targets

A strategy may set `stop_loss` and `take_profit`. After one of them, the engine stays flat until `on_bar` answers something
different from before: a strategy that always answers 1 never re-enters. One bar does not tell which level was reached first, so
the stop is assumed first and such bars are counted. Give finer data of the same market to replay them:

```bash
backproof download-data BTCUSDT --interval 1h --start 2026-01-01
backproof download-data BTCUSDT --interval 1m --start 2026-01-01
backproof backtest -s DipBuyer --symbol BTCUSDT-1h --detail BTCUSDT-1m
backproof validate -s DipBuyer --symbol BTCUSDT-1h --detail BTCUSDT-1m
```

Models and checks cannot see information about the future that is already inside your price file (for example a `volume` column
computed from later prices).

In simulations on random walks the `ml` p-values came out high on average: they err on the side of "no skill shown".

`pairs` and `portfolio` trade at the close that produced the signal, unlike the strategy engine, which fills at the next open.
`portfolio` shrinks the covariance matrix by 5% towards its diagonal. `surface` keeps strikes between 0.6 and 1.6 times the
forward.

Finer data must reproduce the high and low of the bars it replays (within 0.2% on 90% of them): use the same source for both.

### Windows and dates

- Every window (`--train`, `--test`, `--window`, `--horizon`) counts **bars**: on hourly data 730 bars are about a month.
- `walk-forward` trades full windows only and says how many of the latest bars are left out.
- `backtest --start` begins with empty indicators. The unseen columns of `optimize` and `validate` are slices of a run that
  saw the earlier data, so the two can differ for the same dates.
- `--end` includes that day in every analysis command; in `download-data` it stops before it.
- Markets compared bar by bar (`--symbols`, `pairs`, `cointegration`, `portfolio`) need the same bar length.

## Machine learning, walk-forward

`backproof ml` trains models on past rows only, leaves out the rows whose label was not yet known (purging), predicts the next
period, and compares each model's positions with the same positions shifted in time. Ridge and logistic regression are built in;
`forest` and `boosting` need `pip install ".[ml]"`. On the demo data (synthetic: these figures say nothing about any market):

**DEMO_A**, unseen periods from 2021-02-18: 730 bars of training, next 90 predicted, target 5 bars ahead

| Model | Return | Sharpe | Max drawdown | Trades | Accuracy | Majority guess | Random timings as good |
|---|---|---|---|---|---|---|---|
| ridge | -71.7% | -0.57 | -80% | 220 | 51.5% | 50.9% | 92.7% |
| logistic | -60.6% | -0.38 | -79% | 216 | 51.7% | 50.9% | 80.4% |

Buy and hold: +3.3%, Sharpe 0.33. A model whose last column is above 5% has not shown timing skill. With 2 model(s) tried, one passing by luck becomes more likely with each extra model.

## Cross-validation, cointegration, portfolios

```bash
backproof overfit -s SmaCross                    # probability of backtest overfitting (CSCV)
backproof ml-cv --models ridge forest            # combinatorial purged cross-validation, several histories per model
backproof cointegration DEMO_A DEMO_B            # Engle-Granger, with the half-life of the gap
backproof portfolio DEMO_A DEMO_B DEMO_C         # inverse volatility, minimum variance, risk parity against equal weights
```

## Several markets

A `MultiStrategy` receives every market's bar and answers with the share to hold in each:

```python
from backproof.multi import MultiStrategy


class HalfAndHalf(MultiStrategy):
    def on_bars(self, date, bars):                 # {symbol: bar}, finished bars only
        return {symbol: 0.5 for symbol in bars}    # scaled down if the sizes add up to more than 1
```

`backproof backtest -s CrossMomentum --symbols DEMO_A DEMO_B DEMO_C` runs the shipped example, and `validate`, `optimize`,
`walk-forward` and `overfit` accept `--symbols` too. `validate` applies the same battery (seven checks apply without stops,
perturbing each market independently). On real daily prices downloaded from Binance, the example is rejected:

```bash
backproof download-data BTCUSDT ETHUSDT SOLUSDT
backproof validate -s CrossMomentum --symbols BTCUSDT ETHUSDT SOLUSDT --start 2022-01-01
```

**Validation of CrossMomentum on BTCUSDT, ETHUSDT, SOLUSDT**, 2022-01-01 to 2026-11-29, parameters {'lookback': 60, 'every': 20}

| Check | Result | What was found |
|---|---|---|
| causality | PASS | decisions never depended on later data |
| costs | FAIL | -44.1% as configured, -48.9% with doubled costs |
| fill_detail | N/A | stops and targets are not supported on several markets |
| random_timing | FAIL | 47.8% of random timings do as well (Sharpe 0.10, random median 0.07) |
| perturbed_prices | FAIL | Sharpe stays positive on 78% of 200 noisy histories (median 0.16) |
| out_of_sample | FAIL | from 2025-06-09: Sharpe -0.33 against -0.49 for equal weights held |
| deflated_sharpe | FAIL | 33.0% probability of beating what luck gives over 6 combination(s), before 2025-06-09 |
| overfitting | WARN | the variant chosen on half the data ranks in the lower half of the other in 30% of 924 splits, and loses money there in 22% (6 variants) |

**Verdict: REJECTED** (failed: costs, random_timing, perturbed_prices, out_of_sample, deflated_sharpe)

## Volatility and hedging

```bash
backproof garch --symbol DEMO_A                    # GARCH(1,1), scored on later data against a rolling window
backproof hedge --implied 0.7 --realised 0.5       # sell an option, hedge its delta, see what remains
```

## Web page

```bash
backproof web                     # http://127.0.0.1:8765
```

Run checks and read reports with charts: candles with the trades marked, equity and drawdown, returns by month, rolling Sharpe
and volatility, the clouds of noisy histories and of shuffled trades, the distributions behind the checks, parameter maps,
correlations, the volatility smile and surface, regimes. Everything is drawn by the page itself, with no outside service.

The page listens on this machine only and **has no password**; running a strategy executes your Python files. To read it from
another machine, open an SSH tunnel, or put it behind a private proxy that authenticates (a personal VPN) and name that
address: `backproof web --allow-host machine.example.net:8445`. Never expose it to the public internet.

## Commands

| Area | Commands |
|---|---|
| Set up | `init`, `show-config`, `new-config`, `new-strategy`, `list-strategies` |
| Data | `download-data`, `download-options`, `list-data`, `list-exchanges`, `list-markets`, `list-pairs`, `list-timeframes`, or drop your own CSV in `data/` |
| Research | `backtest` (one market, several markets, or `--pairs`), `compare`, `validate`, `stress`, `optimize`, `walk-forward`, `overfit`, `hyperopt`, `hyperopt-list`, `hyperopt-show`, `list-hyperoptloss`, `ml`, `ml-cv` |
| Forward test | `paper` (no order is ever sent) |
| Quant tools | `price` (Black-Scholes, Monte Carlo, Greeks), `tree`, `iv`, `surface`, `hedge`, `garch`, `pairs`, `cointegration`, `kalman`, `portfolio`, `frontier`, `kelly`, `var`, `regimes` |
| Interfaces | `web`, and `skill`, which prints instructions for AI agents |

Every command accepts `--json`. Exit codes: `0` done, `1` strategy rejected, `2` something to fix in the call, `3` unexpected
error. Reports and pictures are written to `results/`.

## Writing a strategy

```python
from collections import deque

from backproof.strategy import Strategy


class Breakout(Strategy):
    params = {"lookback": 20}
    grid = {"lookback": [10, 20, 40, 60]}      # what `optimize` and `deflated_sharpe` consider

    def setup(self):
        self.closes = deque(maxlen=self.p["lookback"])

    def on_bar(self, bar):                       # one finished bar at a time
        high = max(self.closes, default=float("inf"))
        self.closes.append(bar.close)
        return 1.0 if bar.close > high else 0.0  # wanted exposure from -1 to 1, filled at the next open
```

More: [docs/strategies.md](docs/strategies.md). Strategy files are Python and are executed when loaded: read the ones you did
not write.

## How it compares

[Freqtrade](https://github.com/freqtrade/freqtrade) is a complete crypto trading bot: live trading, exchanges, Telegram, a web
interface, machine learning. backproof is much smaller and does not trade. Its subject is whether a result can be believed,
plus a few quantitative tools. It shares no code with Freqtrade.

## Limits

- Fills inside a bar are only as good as the finest data given; no order book.
- Ratios are annualised by counting the bars per year in your dates (about 365 for crypto, 261 for weekdays without holidays,
  the real count for session data). A user directory created before 0.5 contains `"periods_per_year": 365`: set it to `"auto"`.
- Strategies on several markets have no stops, and `compare` and `ml` take one market at a time.
- Short positions pay no borrowing or funding cost.
- Constant fee and slippage by default; `--slippage-model` adds a rule-of-thumb impact that depends on volatility and order size (not an order book: docs/validation.md).
- Data you download comes from the providers' public interfaces and is subject to their terms.

## Roadmap

Not built yet: stops on several markets, other volatility models (GJR, Student-t), Johansen cointegration, custom
machine learning features.

## Development

```bash
pip install -e ".[dev]" && python -m pytest
```

Every release is tested on Linux, macOS and Windows with Python 3.10 and 3.13.

Research software, not investment advice. MIT licence.
