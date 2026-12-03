# Freqtrade and backproof

backproof follows the working habits of [Freqtrade](https://www.freqtrade.io): a directory of settings, strategies and data, and one
command line for downloading, backtesting, searching parameters and (planned) trading. It is a separate program under the MIT
licence with its own code; the table says where it stands. A Freqtrade setting that backproof does not run yet is **refused by name**
in `backproof.json`, so that it is never silently ignored.

| Freqtrade | backproof |
|---|---|
| `new-config`, `show-config`, `create-userdir` | `new-config`, `show-config`, `init` |
| `download-data` (exchange, pairs, patterns, timeframes, `--days`, `--timerange`, `--prepend`, `--erase`, `--new-pairs-days`, `--include-inactive-pairs`, trading mode) | `download-data` with the same options, CSV files only |
| `list-exchanges`, `list-markets`, `list-pairs`, `list-timeframes`, `list-data` | the same names |
| `convert-data` | `convert-data --format-from csv --format-to json\|parquet\|feather` (parquet and feather need `pip install pyarrow`); the engine reads CSV, so this is for moving files in and out. `convert-trade-data`, `trades-to-ohlcv`, `--dl-trades`, hdf5: not planned |
| `list-strategies`, `new-strategy` | the same names |
| `backtesting` | `backtest --pairs ...`: one strategy on several pairs with `--max-open-trades`, `--stake-amount`, `--timeframe`, `--timerange`, `--breakdown`, `--export`, and `stoploss`, `minimal_roi`, `trailing_stop*` on the strategy ([docs/backtesting.md](backtesting.md)). `backtest` on one market or `--symbols` keeps the exposure model |
| `backtesting-analysis`, `backtesting-show` | partly in `backtest` and `stress` (trades, win rate, profit factor, order of trades, regimes) |
| `hyperopt`, `hyperopt-list`, `hyperopt-show`, `list-hyperoptloss` | the same names: random then local search of the strategy grid, roi, stoploss and trailing spaces, six losses, `--min-trades`, `--random-state`, `--early-stop`, with a part of the period kept out ([docs/hyperopt.md](hyperopt.md)). `-j/--jobs N` runs N candidates at once on Linux (the same seed and N give the same epochs); all the spaces (buy/enter, sell/exit, roi, stoploss, trailing, protection, trades), thirteen losses (six with our own formulas), your own loss class, the best epoch saved and reused (`--disable-param-export`). `optimize`, `walk-forward` and `overfit` stay for the single-market model |
| `lookahead-analysis`, `recursive-analysis` | `validate` (causality check, and seven more checks) |
| `plot-dataframe`, `plot-profit`, `webserver` + FreqUI | `web`: charts for every report |
| `trade` in dry-run mode | `paper`: a strategy run forward on real candles, nothing sent anywhere; trades are the ones `backtest --pairs` gives, and a trade already told is never rewritten |
| `trade` live, Telegram, REST API | `trade` on Binance spot (test network by default, `--live` for real money), Telegram notices and the commands `/status /balance /profit /count /stopentry /startentry /forceexit /stop /start`; tested against a simulated exchange only ([live-trading.md](live-trading.md)); REST API and futures: not yet |
| Order types, `unfilledtimeout`, `entry_pricing`, `stoploss_on_exchange` | limit and market orders, timeouts with partial fills, stop-limit on Binance spot, price side and last balance ([live-trading.md](live-trading.md)); no order-book depth, no exchange trailing, no `order_time_in_force` |
| Strategies and protections | Freqtrade-style strategy files run unchanged ([freqtrade-strategies.md](freqtrade-strategies.md)); protections `StoplossGuard`, `MaxDrawdown`, `CooldownPeriod`, `LowProfitPairs` with `--enable-protections` |
| FreqAI | `ml`, `ml-cv` (walk-forward and purged cross-validation), and `AdaptiveModel`, a strategy that retrains a model as it goes and works in every mode ([docs/ai.md](ai.md)). Reinforcement learning, feature engineering functions and outlier removal: not yet |
| `edge`, `strategy-updater`, `convert-db`, `install-ui` | not planned |

## Known differences in the multi-pair backtest

The rules are in [backtesting.md](backtesting.md). Where backproof deliberately differs from what you may expect:

- a strategy says long, short or flat with the sign of `on_bar` (there are no `populate_*` functions and no dataframes);
- inside one bar the stop is tested before the target, and the trailing level uses earlier highs only;
- no leverage, funding, custom stake or exit callbacks, informative pairs or order book data;
- the look-ahead check of `backtest --pairs` runs on the first pair only; `validate --pairs` checks every pair;
- results are not meant to be identical to Freqtrade's: compare trade lists before trusting a number.

## What a comparison with Freqtrade 2026.10 showed

The same strategy and data, 3 pairs of 1-hour Binance candles, 15 January to 1 March 2026, 2 open trades, a stake of 100 and a fee of 0.1%:

- **Entries, exit signals, stop and slots:** 125 of Freqtrade's 128 trades are in backproof's list with the same pair, the same
  entry time, the same entry price and the same exit time. Their profits differ by at most 0.025 on a stake of 100: Freqtrade
  rounds amounts and prices to the exchange's precision. Two of the three others are trades Freqtrade force-closes at the end of
  the period (backproof values them as open). The third is explained by a rule: on 21 January 16:00 Freqtrade's ETH/USDT trade was
  stopped out inside the bar, and Freqtrade then **entered SOL/USDT at that same bar's open** with the slot the stop had freed
  (and was stopped out in the same bar). backproof frees the slot for the **next** bar's entries, which is more conservative.
- **With a target table and a trailing stop:** 172 trades against 196, a profit of -49.9 against -40.8. The difference is the order
  inside a bar: Freqtrade lets the bar's own high move the trailing stop before its low is tested and applies a target before a
  trailing stop; backproof uses earlier highs only and tests stops first. Freqtrade found 44 trailing exits where backproof found 22.

Compare trade lists before trusting a number from either program.

backproof adds what Freqtrade does not: the validation battery, the probability of overfitting, deflated Sharpe ratio, the stress
report, option and volatility tools, pairs and cointegration, portfolios and regimes.
