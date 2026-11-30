# backproof

**Backtest a trading strategy in the terminal, then try hard to prove the result wrong.**

Most backtests look good. `backproof validate` looks for the usual reasons why: a peek at future data, costs, luck, a parameter
search that fitted the past. It is a research tool: it uses public data, needs no account or key, and **never places an order**.

## Quick start

```bash
git clone https://github.com/Philippeh5/backproof && cd backproof
pip install .

backproof init my_research          # synthetic demo data and example strategies
cd my_research
backproof backtest -s SmaCross
backproof validate -s SmaCross      # the important one
```

Python 3.10 or later. Everything above works offline. The demo data (`DEMO_A`, `DEMO_B`, a made-up option chain) is generated on
your machine and is not market data. For real prices:

```bash
backproof download-data BTCUSDT ETHUSDT --start 2019-01-01   # Binance public data, no account
backproof backtest -s SmaCross --symbol BTCUSDT
backproof download-options && backproof surface --file deribit_btc_options.csv
```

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

The exit code is `1` when any check fails, so it can gate a pipeline. Details and limits: [docs/validation.md](docs/validation.md).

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
| out_of_sample | FAIL | from 2023-10-17: no positive risk-adjusted return (Sharpe -0.42 against -1.20) |
| deflated_sharpe | FAIL | 66.2% probability of beating what luck gives over 20 combination(s), before 2023-10-17 |
| overfitting | FAIL | the variant chosen on half the data ranks in the lower half of the other in 60% of 924 splits, and loses money there in 31% (20 variants) |

**Verdict: REJECTED** (failed: random_timing, out_of_sample, deflated_sharpe, overfitting)

**Not being rejected does not show that a strategy will make money.** It only means these particular tests did not break it.
`validate` takes well under a minute on 2,500 daily bars.

## Intraday data, stops and targets

A strategy may set `stop_loss` and `take_profit`. One bar does not tell which was reached first, so the stop is assumed first and
such bars are counted. Give finer data to replay them:

```bash
backproof download-data BTCUSDT --interval 1h --start 2026-01-01
backproof download-data BTCUSDT --interval 1m --start 2026-01-01
backproof backtest -s DipBuyer --symbol BTCUSDT-1h --detail BTCUSDT-1m
backproof validate -s DipBuyer --symbol BTCUSDT-1h --detail BTCUSDT-1m
```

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

`backproof backtest -s CrossMomentum --symbols DEMO_A DEMO_B DEMO_C`, and the same with `validate`, which applies the same battery
(seven checks apply without stops, perturbing each market independently, and counting the `grid` for the deflated Sharpe ratio and overfitting). On the demo data, which was generated with slowly drifting trends that a momentum rule
can pick up, so the very large figure below says nothing about real markets:

**CrossMomentum on DEMO_A, DEMO_B, DEMO_C**, 2019-01-01 to 2025-11-04

|  | Total return | Per year | Sharpe | Sortino | Max drawdown | Trades |
|---|---|---|---|---|---|---|
| CrossMomentum | +5128.0% | +78.3% | 1.33 | 2.07 | -47% | 62 |
| Equal weights, held | +281.7% | +21.6% | 0.67 | 0.99 | -45% | 3 |

And the same strategy under `validate`. Nothing rejects it on this made-up data, but note the warning: which parameters you
pick tells little.

**Validation of CrossMomentum on DEMO_A, DEMO_B, DEMO_C**, 2019-01-01 to 2025-11-04, parameters {'lookback': 60, 'every': 20}

| Check | Result | What was found |
|---|---|---|
| causality | PASS | decisions never depended on later data |
| costs | PASS | +5128.0% as configured, +4663.7% with doubled costs |
| fill_detail | N/A | stops and targets are not supported on several markets |
| random_timing | PASS | 0.3% of random timings do as well (Sharpe 1.33, random median 0.11) |
| perturbed_prices | PASS | Sharpe stays positive on 100% of 200 noisy histories (median 1.23) |
| out_of_sample | PASS | from 2023-10-17: Sharpe 0.91 against 0.32 for equal weights held |
| deflated_sharpe | PASS | 99.3% probability of beating what luck gives over 6 combination(s), before 2023-10-17 |
| overfitting | WARN | the variant chosen on half the data ranks in the lower half of the other in 77% of 924 splits, and loses money there in 1% (6 variants): picking one tells little, but the choice rarely loses, as when variants perform alike |

**Verdict: NOT REJECTED**

## Volatility and hedging

```bash
backproof garch --symbol DEMO_A                    # GARCH(1,1), scored on later data against a rolling window
backproof hedge --implied 0.7 --realised 0.5       # sell an option, hedge its delta, see what remains
```

## Web page

```bash
backproof web                     # http://127.0.0.1:8765
```

Run checks and read reports in the browser. It listens on your machine only, because running a strategy executes Python; from
another computer, use an SSH tunnel (`ssh -L 8765:127.0.0.1:8765 host`).

## Commands

| Area | Commands |
|---|---|
| Set up | `init`, `show-config`, `new-strategy`, `list-strategies` |
| Data | `download-data`, `download-options`, `list-data`, or drop your own CSV in `data/` |
| Research | `backtest`, `compare`, `validate`, `optimize`, `walk-forward`, `overfit`, `ml`, `ml-cv` |
| Quant tools | `price` (Black-Scholes, Monte Carlo, Greeks), `iv`, `surface`, `hedge`, `garch`, `pairs`, `cointegration`, `portfolio`, `var`, `regimes` |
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
- Strategies on several markets have no parameter search command, no stops and no web page entry yet.
- Short positions pay no borrowing or funding cost.
- Constant fee and slippage, no market impact.
- Data you download comes from the providers' public interfaces and is subject to their terms.

## Roadmap

Not built yet: parameter search for several markets, other volatility models (GJR, Student-t), Johansen cointegration, custom
machine learning features.

## Development

```bash
pip install -e ".[dev]" && python -m pytest
```

Tested on Linux with Python 3.10 and 3.12. The CI workflow also targets macOS and Windows.

Research software, not investment advice. MIT licence.
