# Changelog

## 0.24.0
- **Ergonomics** (no change to any check or verdict):
  - The README / getting-started path works offline: the one-market engine applies the plain `stoploss` of a rules or Freqtrade-style strategy (`Strategy.stop_level`; ROI tables and trailing stops are still refused there), so `build-strategy MyDip --preset rsi_dip` then `backtest`, `validate` and `form` run on the demo data; `--pairs DEMO_A` says to use `--symbol`; `init` and `build-strategy` print the next command that works offline. A smoke test replays the path from an empty home directory.
  - `validate` prints one progress line per check on stderr (`[4/8] random_timing: ...`).
  - Demonstration data (`DEMO_*`) is announced at the top of `backtest`, `validate`, `stress` and `compare` outputs and reports, and as `demo_data` in the JSON.
  - Added to what `validate` and `backtest` say (information only, no verdict or exit code changes): the Sharpe ratio with its 95% interval and the years needed to tell it from 0 (`stats.sharpe_interval`, `stats.min_track_record`); alpha and beta against the asset with the share of time in a position (`stats.alpha_beta`); two more gates, `return_vs_drawdown` (`validate.min_return_to_drawdown`, 2) and `track_record` (`validate.min_track_record_years`, 1); a count of the validations of a strategy on the same data with different settings, with a warning from the second, and `backproof trials -s NAME` to read the journal.
  - After an independent review: a `--quick` run is no longer counted as a different look (the draws are left out of the comparison), the "exposure explains the return" sentence only appears when beta or R-squared is material, the report line names the real file and survives a path on another drive, a strategy with `use_custom_stoploss` is refused on one market instead of having it ignored, the `track_record` gate and a warning need at least 30 closed trades, the quick-run banner shows the real numbers, the demonstration banner also covers `optimize`, `walk-forward` and `overfit`, `trials -s UNKNOWN` says the strategy does not exist, and "1 year" agrees.
  - `validate` ends with a verdict in plain words and the next command (`summary` in the JSON), the path of the report, and a note on stderr when the exit code is 1; the third gate is named `positive_after_split` so that it is not mistaken for the `out_of_sample` check; docs/lire-un-verdict.md explains the output and the words.
- **Slippage model (optional, off by default)**: `--slippage-model` / `slippage_model` adds a price impact that grows with recent volatility and with the order size compared with the usual candle (docs/validation.md; not an order-book simulator, its limits are listed there). The `costs` check scales it with the other costs; modes that cannot apply it refuse it.
- **Trials are counted for the deflated Sharpe ratio**: `optimize` and `hyperopt` record every combination tested (each once per market) in `results/trials.json`; `validate` (one market, several markets, multi-pair) and the luck figure of `hyperopt` use `max(grid, recorded)` as the number of trials and say where it comes from.
- **Gates in the output of `validate`** (one market, several markets, multi-pair): at least 50 trades (`validate.min_trades`), ahead of buying and holding after costs, positive after the split, each with its own verdict. They sit below the verdict and do not change it or the exit code.
- **`perturbed_prices` tells where the real result sits** among the noisy histories (the status is still decided by the share of positive Sharpe ratios) and, for information, compares it with histories rebuilt from shuffled blocks of bars (`stats.block_resample`), for one and for several markets.
- `ml.walk_forward(..., strict=False)` for strategies that compute their probabilities inside `prepare` (shorter histories give no probability instead of an error).
- docs/essais-notes-trading.md and docs/essais/: two ideas from trading notes (volatility targeting; a machine-learning filter on entry signals) run with backproof on public candles, with their negative results, a control with no edge, and the scripts to reproduce them.
- The same trials on seven markets (BTC, ETH, SOL, BNB, XRP, ADA, LINK) with a control with no timing information on each (docs/essais-notes-trading.md, `docs/essais/multimarche.sh`): the base rule, the overlay and the filter are compared with what bars drawn again at random produce; the filter and the overlay's Sharpe gain do not stand apart from it.

## 0.23.0
- **Onboarding.** `backproof setup` (questions: exchange, pairs, bar length, stake; keys go to `.env` without echo; offers the data and a first strategy) and a web page with *Start*, *Build a strategy*, a step-by-step *Run* and a *Guide*.
  The page writes settings, and keys only when started with `--allow-keys` (write only: it never shows them back); it still never starts a trade.
- **Strategies without code**: `strategies/<Name>.rules.json` (indicators, conditions, crosses, stop and target), checked and run by a fixed engine in every mode; `build-strategy` and the web builder; five examples (docs/no-code.md).
- `validate` is a mode of `form` and of the web form; `GET /api/coverage` says which candle files exist.
- `trade --equity-stop AMOUNT`: a STOP file when the bot's profit falls that far from its best.
- `custom_entry_price`: limit entries in backtest, validate, hyperopt and paper (filled if the bar reaches the price; live `trade` refuses it for now).
- Reports: expectancy, SQN, streaks, time in a trade, drawdown dates, best and worst day, long/short split; hyperopt reports open in the page with charts (progress, plateau or spike per parameter).
- `signal-test`: do the entry signals carry information? (average return after a signal against random bars, permutation p-value).
- Hardening after a sixth independent trial: a bad rules file is refused before it is written and listed with its reason (it no longer breaks the other strategies); unknown keys in a rules file are refused; the `breakout` example can trade (`highest` and `lowest` look at the bars before the current one);
  the grid of a rules strategy stays under what `validate` accepts; a number 0 is kept in generated commands (`--fee 0`, `--holdout 0`); settings are saved one at a time and written in one step; `setup` checks every answer before writing anything;
  `build-strategy` never replaces a strategy silently; `.env` is created readable by you only; Freqtrade callbacks are called by keyword; partial exits no longer inflate the win rate; a losing best epoch is not saved by hyperopt.
- `doctor` (installation, settings, data, keys by name), `--fee`, `list-reports`, `show-report`, `recursive-analysis`, Telegram `/whitelist` and `/blacklist`.

## 0.22.0
- Trade history of the live bot rebuilt from its journal: `show-trades`, and the Telegram commands `/trades`, `/daily`, `/weekly`, `/monthly`, `/performance`, a fuller `/profit` and a `/status` with the profit of each open trade.

## 0.21.0 (published inside 0.22.0)
- Hyperopt as in Freqtrade: spaces `sell`/`exit`, `enter`, `protection` and `trades` (and the default is now buy sell roi stoploss trailing), `RealParameter` and `.range`, six more losses (daily Sharpe and Sortino, ShortTradeDur, MaxDrawDownRelative, MaxDrawDownPerPair, MultiMetric: formulas are ours),
  a loss of your own (`HyperOptLoss`), and the best epoch saved in `strategies/<Strategy>.json` and used by the next runs (`--disable-param-export`).
- `pairlists` (VolumePairList, PercentChangePairList, StaticPairList and the filters Age, Price, RangeStability, Volatility, Offset, Shuffle) computed from stored candles, with `--enable-dynamic-pairlist` in backtest, validate and hyperopt; always on in paper and trade. Live-only plugins refused by name.
- `confirm_trade_entry`, `confirm_trade_exit` (not for stops) and `custom_stake_amount` run in the replay (backtest, validate, hyperopt, paper, and so in `trade`, which follows the replay).
- `position_adjustment_enable` and `adjust_trade_position`: add to or cut an open position (average entry, partial exits as closed trades) in backtest, validate, hyperopt and paper. Refused by live `trade` for now.

## 0.20.0
- Live order style read from the strategy as in Freqtrade: `order_types` (limit or market entry and exit), `unfilledtimeout`, `entry_pricing` / `exit_pricing` (`price_side`, `price_last_balance`), `stoploss_on_exchange`.
  Unfilled limit orders are cancelled after the timeout and partial fills are kept; the stop-limit order is cancelled before another exit and found again after a restart (docs/live-trading.md).
  Tested only against a simulated exchange.

## 0.19.0
- `@informative`, `informative_pairs()`, `self.dp`, `merge_informative_pair` (multi-timeframe and cross-pair strategies); live `trade` refreshes those tables too.
- Freqtrade callbacks `custom_stoploss` (with `use_custom_stoploss`) and `custom_exit` run, with a `trade` object; `enter_tag` / `exit_tag` are kept on each trade (export, report table, JSON); `metadata["pair"]` is filled (docs/freqtrade-strategies.md).

## 0.18.1 (published inside 0.19.0)
- A strategy that defines `custom_roi`, `bot_start`, `check_entry_timeout`, `check_exit_timeout`, `adjust_order_price`, `adjust_entry_price`, `adjust_exit_price` or `plot_annotations` is refused by name (it ran with the callback ignored).
- `convert-data` leaves the options file alone.

## 0.18.0
- The 0.16.0 CI failed on Windows in one test of `form` (the test runner there has a terminal-like standard input); `form` now treats a failed question as an error with a message, and the tests no longer depend on a terminal. `v0.16.0` was never tagged.
- `hyperopt -j N`: N candidates at once (Linux; the same seed and N give the same epochs). `convert-data`: csv to and from json, parquet, feather (extra `formats`).
- Protections: `StoplossGuard`, `MaxDrawdown`, `CooldownPeriod`, `LowProfitPairs` from a `protections` property of the strategy; `--enable-protections` in backtest, validate and hyperopt, always on in paper and trade (docs/freqtrade-strategies.md).

## 0.17.0 (published together with 0.18.0)
Found by a fifth independent trial (all fixed, with tests):
- A grain left by rounding and fees is no longer counted as an open trade (no zero-size sales, the slot is freed).
- An order whose outcome is unknown is asked about at the start of the next cycle and blocks new orders on its pair; after three "never heard of it" it is written off.
- `/forceexit` obeys STOP and unknown orders; `/stop` no longer ends the bot (`/start` resumes); `/balance` asks about a real pair; old Telegram messages are dropped before any command is answered.
- A line torn by a crash no longer swallows the next journal record; the lock is never removed by another bot; a network error in a cycle is retried instead of stopping the bot.
- Web form: no word can become an option (`--live`, `--dir`); wrong modes are 400, not 500; negative stakes and open trades are refused.
- Strategies written the Freqtrade way run unchanged: `IStrategy` with `populate_indicators/entry_trend/exit_trend`, `enter_long`/`exit_long` columns,
  `IntParameter`/`DecimalParameter`/`CategoricalParameter`/`BooleanParameter`, `startup_candle_count`; `from freqtrade.strategy import ...` works without Freqtrade
  and `talib.abstract` (SMA, EMA, RSI, ATR, MACD, BBANDS) without TA-Lib. What is not run is refused by name (docs/freqtrade-strategies.md).

## 0.16.0
- `backproof form backtest|hyperopt|trade|ai`: the same fields for the four modes, asked as questions in the terminal (`--print`, `--all`, `--no-ask`);
  the command is printed so it can be typed directly next time. A value follows what you typed, then the strategy, then `backproof.json` (docs/forms.md).
- The web page has a "Strategy form" with the same fields: run backtest, hyperopt and ai from it; `trade` only shows the command to paste (never started from the page, never `--live`).
- `form-spec` prints the fields and their defaults as JSON.

## 0.15.0
- `trade`: live trading on Binance spot (ccxt), **test network by default**; real money with `--live`. Same settings as Freqtrade (`--stake-amount` an amount or `unlimited`, `--max-open-trades`,
  exits, defaults from `backproof.json`); optional `--daily-loss-limit` and `--max-slippage`; a `STOP` file halts it.
- Orders carry a deterministic client id, are never resent after a timeout (the exchange is asked first), every step goes to `live/journal-*.jsonl`.
- The bot only sells what its own fills say it bought; no shorts on spot; it does not chase an entry it missed.
- Only `src/backproof/venues/binance_spot.py` sends orders, through an allow-list of ccxt calls (no withdrawal, transfer, margin or futures).
- Telegram from `trade`: notices and Freqtrade's commands (`/status /balance /profit /count /stopentry /startentry /forceexit /stop /start`), from your chat only (`docs/live-trading.md`).
- **Tested only against a strict simulated exchange**, not yet against a real sandbox.

## 0.14.2
Found by a fourth independent trial.
- `hyperopt`: the search period ends at the start of a whole day, so the printed `--timerange` reproduces an hourly epoch exactly; result files carry the options of the search.
- `paper` warns when stored candles were revised and trades told earlier changed.
- `frontier --allow-short` no longer fails on three assets, and says when there is no maximum Sharpe portfolio.
- Holes inside stored files are fetched again; shares are not reported as having holes; the backtest warns about holes.
- Open trades are valued net of the entry fee; `tree` gives the early exercise premium against the European tree (and caps steps); `kelly` says when it hit the cap.
- **Newly refused:** `fee` above 2%, a `minimal_roi` whose profit rises with time, a non-boolean `trailing_stop`, `--process` below 0, a reversed `--timerange`.

## 0.14.1
- The efficient frontier and the portfolio weights use an exact solver: the iterative one failed on some platforms (found by the CI).
- Tests no longer assume `/` in file paths, which broke them on Windows.

## 0.14.0
- `validate --pairs ...`: the eight checks of `validate` on the multi-pair account (docs/backtesting.md).
- `twelvedata` provider (stocks, ETFs, indices, forex, crypto) with your own key in `.env`; the web page never uses a source that needs a key.
- `AdaptiveModel` (`strategies/ai.py`, library `backproof.ai`): a strategy that retrains a model every few bars on a rolling window of
  labels already known; works in every mode (docs/ai.md).
- `kelly` (a bet, a strategy or an asset), `tree` (binomial tree, European and American), `frontier` (minimum variance, maximum Sharpe and
  the efficient frontier, in hindsight), `kalman` (a slowly moving hedge ratio): each checked against a formula.
- `paper`: a strategy run forward on real candles, nothing sent anywhere; it replays the stored candles each cycle, so a restart cannot
  change the story and a trade already told is never rewritten.
- `docs/live-trading.md` and the order logic of live trading (`live.py`) tested against a fake exchange that fails on purpose. There is no
  adapter for a real exchange and no command that places an order.

## 0.13.0
- `hyperopt`, `hyperopt-list`, `hyperopt-show`, `list-hyperoptloss`: search the grid, roi, stoploss and trailing settings of a
  strategy on several pairs; seeded, with a part of the period kept out and the number of candidates tried shown (docs/hyperopt.md).
- `backtest --pairs ... --set stoploss=-0.1 --set minimal_roi='{"0": 0.05}'` sets exit settings from the command line.

## 0.12.0
- `backtest --pairs ...`: one strategy on several pairs with `--max-open-trades`, `--stake-amount`, `--timeframe`, `--timerange`, `--breakdown`
  and `--export trades`; the strategy may set `stoploss`, `minimal_roi`, `trailing_stop`, `trailing_stop_positive`,
  `trailing_stop_positive_offset`, `trailing_only_offset_is_reached` and `timeframe`. Rules in docs/backtesting.md.
- Settings `timeframe`, `max_open_trades` and `stake_amount` in `backproof.json`.
- **Newly refused:** a strategy that sets the exit attributes above is refused by every other command (they would not apply them);
  `stoploss`, `minimal_roi`, `trailing_stop*` in `backproof.json` and `dry_run_wallet` are refused with a message saying where they go.
- Not covered by `validate`: the report says so, and runs the look-ahead check on the first pair.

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
