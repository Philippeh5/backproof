# The stress report

`backproof stress -s MyStrategy` asks how fragile a result is. **It gives no verdict**: `validate` does. None of these figures was
calibrated as a test, and a result that survives all of them can still be luck. One market at a time; `--detail` and `--param`
work as in `backtest`.

## Closed trades
A trade runs from the moment a position is taken until it is flat again, or turned to the other side; its result is the change
of the account over that time, costs included. A position still open at the end is not counted. Win rate is the share of trades
that gained; profit factor is the sum of the gains divided by the sum of the losses, in percent of the account. A ratio without
meaning (no trade, no losing trade) is shown as a dash and is `null` in JSON.

## Nearby settings
Each numeric setting is moved by 10% and 20% (small whole numbers by one step), one at a time. The report says **fragile** when
fewer than 80% of these neighbours keep a positive Sharpe ratio, or their median is under half the chosen one. The opposite is
not praise: in a simulation, 83% of positive results from a moving-average rule on random walks (118 cases) were not fragile
either.

With two or more settings in the `grid`, a map shows the Sharpe ratio across the first two. Look for a wide good area, not a
single good cell.

## Order of the trades
The closed trades are shuffled 2,000 times. The end result is the same in every order; the deepest fall on the way is not. The
report compares the drawdown that happened with the others, all measured between closed trades (the daily drawdown is deeper).
It assumes that trades do not depend on each other. At least 20 closed trades are needed.

## Market regimes
A two-state model (calm, turbulent) is fitted on the data before the split date. Each bar takes the state known at the close
before it, so a crash does not label itself. States with fewer than 30 bars show no Sharpe ratio.

## Rules of thumb
At least 50 closed trades, more than buying and holding, and a total return of at least twice the worst drawdown. These are
common minimum requirements, not statistics.
