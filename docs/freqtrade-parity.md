# Freqtrade and backproof

backproof follows the working habits of [Freqtrade](https://www.freqtrade.io): a directory of settings, strategies and data, and one
command line for downloading, backtesting, searching parameters and trading. It is a separate program under the MIT
licence with its own code, written from Freqtrade's documentation; the tables say where it stands. A Freqtrade setting that backproof does not run is **refused by name**,
so that it is never silently ignored.

## Commands and settings

| Freqtrade | backproof |
|---|---|
| `new-config`, `show-config`, `create-userdir` | `new-config`, `show-config`, `init`, and `setup` (questions) |
| `download-data` (exchange, pairs, patterns, timeframes, `--days`, `--timerange`, `--prepend`, `--erase`, `--new-pairs-days`, `--include-inactive-pairs`, trading mode) | the same options, CSV files |
| `list-exchanges`, `list-markets`, `list-pairs`, `list-timeframes`, `list-data` | the same names |
| `convert-data` | `convert-data` between csv, json, parquet and feather (`pip install pyarrow`); the engine reads CSV. `convert-trade-data`, `trades-to-ohlcv`, `--dl-trades`, hdf5: not planned |
| `list-strategies`, `new-strategy` | the same names; `build-strategy` makes one without code |
| `backtesting` | `backtest --pairs ...`: several pairs, `--max-open-trades`, `--stake-amount`, `--fee`, `--timeframe`, `--timerange`, `--breakdown`, `--export`, `--enable-protections`, `--enable-dynamic-pairlist`, exits on the strategy; the report adds expectancy, SQN, streaks, drawdown dates ([backtesting.md](backtesting.md)) |
| `backtesting-show`, `backtesting-analysis` | `list-reports`, `show-report`; the report holds trades, exit reasons, entry and exit tags, by-pair table |
| `hyperopt`, `hyperopt-list`, `hyperopt-show`, `list-hyperoptloss` | same names; all spaces, thirteen losses (six with our own formulas), your own loss class, `-j N` on Linux, `--min-trades`, `--random-state`, `--early-stop`, data kept out, the best epoch saved and reused ([hyperopt.md](hyperopt.md)) |
| `lookahead-analysis` | `validate` (a causality check that re-runs on cut and altered data, plus seven more checks) |
| `recursive-analysis` | `recursive-analysis`: the same strategy started later, compared with the full run |
| `plot-dataframe`, `plot-profit`, `webserver` + FreqUI | `web`: reports with charts, settings, a strategy builder, a step-by-step run; it never starts a trade |
| `trade` dry-run | `paper`: the strategy run forward on real candles, nothing sent anywhere |
| `trade` live | Binance spot, test network by default, `--live` for real money, limit and market orders, timeouts, stop-limit on the exchange, an equity stop; tested against a simulated exchange only ([live-trading.md](live-trading.md)) |
| Telegram | notices and `/status /trades /daily /weekly /monthly /performance /profit /count /balance /whitelist /blacklist /stopentry /startentry /forceexit /stop /start`, from your chat only |
| FreqAI | `ml`, `ml-cv`, and `AdaptiveModel`, a strategy that retrains as it goes in every mode ([ai.md](ai.md)) |
| `edge`, `strategy-updater`, `convert-db`, `install-ui` | not planned |

## Strategies

A strategy file written for Freqtrade runs unchanged: `IStrategy`, `populate_*`, `enter_long`/`exit_long`, tags, parameters (`IntParameter`...), `@informative`, `self.dp`, `custom_stoploss`, `custom_exit`,
`confirm_trade_entry/exit`, `custom_stake_amount`, `adjust_trade_position` (not in live `trade` yet), `protections`, pairlists, `startup_candle_count` ([freqtrade-strategies.md](freqtrade-strategies.md)).
`custom_entry_price` runs in backtests as a limit entry (not in live `trade`). Not run, and refused by name: `custom_exit_price`, `leverage`, `bot_start`, `bot_loop_start`, `check_*_timeout`, `adjust_*_price`, `order_filled`, `exit_profit_only`, `ignore_roi_if_entry_signal`.

## Still missing

- Futures, shorts in live trading, leverage and funding.
- Other exchanges for live trading (Binance spot only); candles come from about a hundred exchanges.
- The REST API and a trading page with start and stop.
- A dry-run that simulates open orders and a wallet (`paper` replays candles).
- Limit-order fills for exits in the backtest (so `custom_exit_price`), `--timeframe-detail` with several pairs.
- Reinforcement learning, feature-engineering hooks and outlier removal of FreqAI.
- Webhooks, the other Telegram commands (`/forcelong`, `/delete`...), a trade database beyond the journal.

## Known differences in the multi-pair backtest

The rules are in [backtesting.md](backtesting.md). Where backproof deliberately differs from what you may expect:

- inside one bar the stop is tested before the target, and the trailing level uses earlier highs only;
- orders in a backtest are market orders at the open of the next bar, with a slippage setting Freqtrade does not have;
- callbacks are called at the times written in [freqtrade-strategies.md](freqtrade-strategies.md), which are ours;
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
