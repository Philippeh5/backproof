# Searching settings: `hyperopt`

```bash
backproof hyperopt -s SmaCross --pairs BTC/USDT ETH/USDT SOL/USDT --timeframe 1d --epochs 200 --spaces buy roi stoploss trailing --hyperopt-loss SharpeHyperOptLoss --min-trades 20 --random-state 1
backproof hyperopt-list
backproof hyperopt-show            # the best epoch, and the command that runs it
```

The search runs the multi-pair backtest ([backtesting.md](backtesting.md)) many times with different settings and keeps the
ones with the smallest loss. It is built so that the result is not trusted more than it deserves:

- **Spaces.** `buy` is the `grid` of the strategy (each setting takes one of the listed values); `roi` draws a table of targets
  that falls with time; `stoploss` draws one between -2% and -35%; `trailing` draws the trailing-stop settings (it needs a stoploss).
  `default` is `buy roi stoploss`, `all` adds `trailing`. The spaces `sell`, `enter`, `exit`, `protection` and `trades` are refused:
  they do not exist here yet.
- **Method.** 40% of the epochs are random draws; the rest change one or two things in one of the five best candidates so far.
  A candidate is never run twice, and a combination the strategy refuses (a `ValueError` in `setup`) is skipped.
  `--random-state` fixes the draws: the same seed and the same data give the same epochs. One epoch runs at a time (`--jobs` above 1
  is refused).
- **Losses** (smaller is better; `list-hyperoptloss`): `OnlyProfitHyperOptLoss`, `SharpeHyperOptLoss`, `SortinoHyperOptLoss`,
  `CalmarHyperOptLoss`, `MaxDrawDownHyperOptLoss`, `ProfitDrawDownHyperOptLoss`. The names follow Freqtrade's; the formulas are
  backproof's own and listed by the command. A candidate with fewer closed trades than `--min-trades` is worse than any other.
- **Data kept out.** Every epoch runs on the first 70% of the period only (`--holdout 0.3`, from 0 to 0.9), cut at the start of a whole day so that `--timerange` can say it. The best five are then
  run on the rest, which did not choose them, and shown in the last column. `--holdout 0` keeps nothing out, and says so.
- **How many were tried.** The deflated Sharpe ratio of the best candidate, given the number of candidates, is printed with a
  warning: the best of many looks good by luck. It is read on the data that chose it.
- **Exits.** `--set stoploss=-0.1 --set minimal_roi='{"0": 0.05}'` fixes exit settings by hand (also in `backtest --pairs`).

Every epoch is written to `results/hyperopt_*.json`; the file name carries the options of the search (seed, epochs, loss, spaces...), so a search with other options never replaces another. `hyperopt-show` prints the settings of one epoch and the exact `backtest`
command that reproduces it on the period the search ran on (the `--timerange` leaves out the data kept out); a test checks that this
command gives the same trades and profit as the epoch did. A strategy that fails the look-ahead check is refused before the search.
