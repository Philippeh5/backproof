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
| `convert-data`, `convert-trade-data`, `trades-to-ohlcv`, `--dl-trades`, feather/parquet/json/hdf5 formats | not planned for now (CSV only) |
| `list-strategies`, `new-strategy` | the same names |
| `backtesting` | `backtest`: one market or several, a strategy decides the exposure of each bar. Open-trades limits, stake, ROI table and trailing stop: planned |
| `backtesting-analysis`, `backtesting-show` | partly in `backtest` and `stress` (trades, win rate, profit factor, order of trades, regimes) |
| `hyperopt` | `optimize`, `walk-forward`, `overfit`: grid search with the later data kept out. Random and Bayesian search, loss functions: planned |
| `lookahead-analysis`, `recursive-analysis` | `validate` (causality check, and seven more checks) |
| `plot-dataframe`, `plot-profit`, `webserver` + FreqUI | `web`: charts for every report |
| `trade` (dry run, live), Telegram, REST API | planned: simulation first, live only on explicit request |
| FreqAI | `ml`, `ml-cv` (walk-forward and purged cross-validation): adaptive models inside a strategy are planned |
| `edge`, `strategy-updater`, `convert-db`, `install-ui` | not planned |

backproof adds what Freqtrade does not: the validation battery, the probability of overfitting, deflated Sharpe ratio, the stress
report, option and volatility tools, pairs and cointegration, portfolios and regimes.
