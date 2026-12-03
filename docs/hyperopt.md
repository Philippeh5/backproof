# Searching settings: `hyperopt`

```bash
backproof hyperopt -s SmaCross --pairs BTC/USDT ETH/USDT SOL/USDT --timeframe 1d --epochs 200 --spaces buy roi stoploss trailing --hyperopt-loss SharpeHyperOptLoss --min-trades 20 --random-state 1
backproof hyperopt-list
backproof hyperopt-show            # the best epoch, and the command that runs it
```

The search runs the multi-pair backtest ([backtesting.md](backtesting.md)) many times with different settings and keeps the
ones with the smallest loss. It is built so that the result is not trusted more than it deserves:

- **Spaces.** `buy` (or `enter`): the `grid` of the strategy, and the parameters declared `space="buy"`; `sell` (or `exit`): those declared `space="sell"`; `protection`: parameters used by the
  `protections` property; `roi` draws a table of targets that falls with time; `stoploss` draws one between -2% and -35%; `trailing` draws the trailing-stop settings (it needs a stoploss);
  `trades` draws `max_open_trades` from 1 to 8. `default` is `buy sell roi stoploss trailing` (as in Freqtrade: everything but `protection` and `trades`); `all` adds those two.
  Parameters are `IntParameter`, `DecimalParameter`, `RealParameter`, `CategoricalParameter` and `BooleanParameter` ([freqtrade-strategies.md](freqtrade-strategies.md)); a search tries up to
  nine values of a range (`.range` gives them).
- **Method.** 40% of the epochs are random draws; the rest change one or two things in one of the five best candidates so far.
  A candidate is never run twice, and a combination the strategy refuses (a `ValueError` in `setup`) is skipped.
  `--random-state` fixes the draws: the same seed and the same data give the same epochs. `-j N` runs N candidates at once on Linux (the same seed and N give the same epochs).
- **Losses** (smaller is better; `list-hyperoptloss`): `OnlyProfitHyperOptLoss`, `SharpeHyperOptLoss`, `SortinoHyperOptLoss`,
  `CalmarHyperOptLoss`, `MaxDrawDownHyperOptLoss`, `ProfitDrawDownHyperOptLoss`, `SharpeHyperOptLossDaily`, `SortinoHyperOptLossDaily`, `ShortTradeDurHyperOptLoss`,
  `MaxDrawDownRelativeHyperOptLoss`, `MaxDrawDownPerPairHyperOptLoss`, `MultiMetricHyperOptLoss`. The names follow Freqtrade's; the formulas are
  backproof's own and listed by the command (the last six are written from a one-line description: they will not give Freqtrade's figures). A loss of your own: a subclass of
  `backproof.hyperopt.HyperOptLoss` with `loss(self, trades, equity, metrics, stats)` in a file of `strategies/`, its class name given to `--hyperopt-loss`. A candidate with fewer closed trades than `--min-trades` is worse than any other.
- **Data kept out.** Every epoch runs on the first 70% of the period only (`--holdout 0.3`, from 0 to 0.9), cut at the start of a whole day so that `--timerange` can say it. The best five are then
  run on the rest, which did not choose them, and shown in the last column. `--holdout 0` keeps nothing out, and says so.
- **How many were tried.** The deflated Sharpe ratio of the best candidate, given the number of candidates, is printed with a
  warning: the best of many looks good by luck. It is read on the data that chose it.
- **Exits.** `--set stoploss=-0.1 --set minimal_roi='{"0": 0.05}'` fixes exit settings by hand (also in `backtest --pairs`).

Every epoch is written to `results/hyperopt_*.json`; the file name carries the options of the search (seed, epochs, loss, spaces...), so a search with other options never replaces another. `hyperopt-show` prints the settings of one epoch and the exact `backtest`
command that reproduces it on the period the search ran on (the `--timerange` leaves out the data kept out); a test checks that this
command gives the same trades and profit as the epoch did. A strategy that fails the look-ahead check is refused before the search.

**The best epoch is saved.** Like Freqtrade, `hyperopt` writes `strategies/<Strategy>.json` (parameters and exits of the best epoch) and the next runs of that strategy use it, unless you type
other values; delete the file to go back, or give `--disable-param-export`. The best epoch is **not** saved when it lost money on the data kept out of the search. A file that `hyperopt` did not write is never overwritten, and a file that does not fit the strategy is refused by name.
