# Changelog

## 0.11.0
- `download-data` rewritten around exchanges: any exchange of the ccxt library (`pip install 'backproof[exchanges]'`) besides the
  built-in Binance spot source and CoinGecko (your own paid key), several pairs and bar lengths at once, patterns such as `.*/USDT`,
  futures markets, `--days`, `--timerange`, `--prepend`, `--erase`, `--new-pairs-days`. Updates continue from the last candle.
- Files are written whole or not at all; gaps in an exchange's data are reported; very large requests are refused until accepted.
- `list-exchanges`, `list-markets`, `list-pairs`, `list-timeframes`, `new-config`; `list-data` shows exchange, pair and bar.
- Settings: `exchange` (name, whitelist, blacklist) and `timeframes`. Keys go in a `.env` file; a key in `backproof.json` is refused,
  and so are Freqtrade settings that backproof does not run yet.
- The web page downloads public data (limited to 20 pairs and 10 years).
- **Changed:** `download-data` starting from a later `--start` now continues from the last stored candle instead of refusing; a
  `--start` is no longer defaulted to 2019-01-01 for bars shorter than 4 hours.

## 0.10.0
- Many more charts: candles with entries and exits, returns by month, rolling Sharpe and volatility, closed-trade results, clouds
  of noisy histories and of shuffled trades, the variants behind the deflated Sharpe ratio and the overfitting ranks, correlations
  and weights, the volatility smile and surface, Value at Risk limits, hedging outcomes, the gap between two markets.
- Existing figures and verdicts are unchanged.

## 0.9.0
- `stress`: closed trades, nearby settings, a parameter map, the same trades in other orders, results by market regime.
- `backtest` reports closed trades, win rate and profit factor; every metrics table gains the Calmar ratio.
- A new web page with interactive charts, in light and dark, readable on a phone. `web --allow-host` for a private proxy.
- Every run stores its charts; PNG pictures now show equity and drawdown together.
- The web page shows the folder's name rather than its full path, and no longer logs an error when a reader leaves.

## 0.8.1
Errors found by an independent recomputation of the figures. **Some figures and statuses change.**
- `var`: the next-bar forecast ignored the latest return; `next_day` values change (breaches and p-values do not).
- `regimes`: a collapsed fit (identical returns, an extreme bar) printed absurd figures; it is now reported as such.
- `random_timing`: for rules that repeat exactly, a result that no shift could pass is a warning, not a failure (p unchanged).
- `overfit`: a variant that never trades no longer counts as losing, so the share of losing splits can be lower.
- Documentation: what a rejection means, limits of several checks, fills of `pairs` and `portfolio`.

## 0.8.0
Fixes found by a second first-time user. **Some input accepted before is now refused.**
- Markets with different bar lengths, or few common timestamps, are no longer joined (it let a close from later in the day
  enter a decision).
- `backproof.json` values are checked: for example `cut_points: 0` switched the look-ahead check off and still showed PASS.
- `--detail` must reproduce the high and low of the bars: data with parts missing or shifted prices was accepted.
- `pairs`, `portfolio` and `walk-forward` total returns include the first traded bar; their figures change slightly.
- A strategy name defined in two files is refused instead of running the first one.
- Refused with a message: impossible option inputs, negative stops or targets, infinite prices, negative volume, bad ports,
  files that are not option quotes, strategies without `on_bar` or returning text.
- One unreadable data file no longer breaks `list-data` or the web page; a partly failed download says what was saved.
- `walk-forward` reports the bars it leaves out; `var` speaks of bars; argument errors honour `--json`.

## 0.7.0
Fixes found by a first-time user.
- `--detail` is refused when it is not finer, covers less than 90% of the bars, or is another market (it was accepted).
- `download-data` merges with an existing file instead of replacing a longer history.
- Bad dates and bad price files give a message and exit code 2; bars with high below low are refused.
- A download that would leave a hole next to the existing history is refused.
- Stops and targets set from parameters in `setup()` are now seen by the fill and random-timing checks.
- Counts are numbers in JSON; overfitting Sharpe ratios are annualised.
- Runs with non-default settings get their own report file.
- Clearer messages (symbol names, strategies on several markets, rows shown by `optimize`, single stop).

## 0.6.0
- `optimize`, `walk-forward` and `overfit` run strategies on several markets (`--symbols`); the web page offers them too.

## 0.5.0
- Ratios are annualised from the dates (`periods_per_year: "auto"`).
- The full battery applies to several markets; checks with nothing to test show N/A.
- `overfitting` fails only when the choice is unreliable and often loses on unused data.

## 0.4.0
- `garch`, `hedge`, strategies on several markets.

## 0.3.0
- `overfit`, `ml-cv`, `cointegration`, `portfolio`; overfitting check in `validate`.

## 0.2.0
- Intraday data, stops and targets replayed on finer bars, walk-forward machine learning, local web page.

## 0.1.0
- First release: backtester, validation battery, quantitative tools, command line.
