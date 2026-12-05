# The validation checks

Thresholds are in `backproof.json` under `validate`. Every random step uses the configured `seed`, so a report can be reproduced.

## What a verdict means

The battery is built to be hard to pass, and it also rejects real effects. On synthetic data of 1,500 daily bars, an independent
simulation accepted strategies without skill in 0.7% of 601 cases, but in 2.7% of those whose backtest showed a Sharpe ratio
above 0.5 (149 cases) and 7.3% above 1 (55 cases): the luckier a result looks, the more often it gets through. Modest planted
edges were rejected in roughly a third to a half of cases, mostly by `costs` and `deflated_sharpe`. **Rejected does not mean
there is no edge.** These rates describe that simulation only.

## causality
The strategy is run on the full data, then on data cut at several dates, then on data altered after those dates. Decisions before
the date must be identical. This catches `shift(-1)`, statistics computed over the whole sample, and unseeded randomness.
It cannot see information that is already inside your price file (a survivor-only list of symbols, adjusted or revised data), or
future data fetched from somewhere else by the strategy itself. If it fails, the other checks are skipped.

## costs
The backtest at 0, 1, 2 and 3 times the configured fee and slippage (and, when the slippage model is on, its price impact too).

## fill_detail
Applies to strategies with `stop_loss` or `take_profit` only (otherwise "n/a"). The strategy is run assuming the stop comes first when a bar
reaches both, then assuming the target does, and with `--detail` on the finer data. It fails when profit or loss depends on that
order and no finer data settles it in favour of profit; with finer data on the profit side it warns. A strategy that loses either
way passes this check: `costs` is the one that rejects it. The `costs` and `random_timing` checks use the finer data too.

## random_timing
The strategy's own positions are shifted in time by random offsets and replayed. Exposure and number of changes stay about the
same; only the timing is destroyed. The p-value is the share of shifted versions with at least the same Sharpe ratio. A position
that never changes has no timing to test and fails. The shifts are not independent draws, so treat the p-value as approximate.

A rule that repeats exactly (the same weekday, every 20 bars) has only as many distinct timings as its period: some shifts give
back the very same positions, and the p-value cannot go below their share. When that share alone is above the limit and no other
shift does as well, the check **warns** that it cannot separate skill from luck; it fails if another timing does as well. For
such rules the verdict rests on the other checks, and a lucky one is not rejected here. When the data length is not a multiple
of the period, no shift is an exact copy and the p-value is only approximate. In a test of weekly rules without skill on
random walks, all 25 cases that only warned here were rejected by the other checks, at the default costs; that says nothing about
other costs or markets.

## perturbed_prices
Noise, a fraction of daily volatility, is added to each day's return, and the strategy is re-run. The noise is a change of level
from one bar to the next, so it appears in the gap between bars; the shape inside each bar is kept. Passing mostly shows that the
result does not hang on exact prices: a lucky result with a clearly positive Sharpe ratio usually passes too.

The check fails only if the Sharpe ratio is not positive on enough noisy histories (`min_positive_perturbations`, 80%): a strategy
that does not survive a light noise is overfitted to the exact prices. It also tells **where the real result sits in the cloud** of
noisy ones ("the real Sharpe is above 62% of them"), and says so when it is above the top 5%: that is not judged, because noise also
dilutes a real effect.

Second, for information only, the strategy is run on **histories rebuilt from shuffled blocks** of 20 consecutive real bars (half as
many as noisy ones, at least 10; the same blocks for every market when there are several, to keep their links; not done in the
multi-pair battery, whose pairs do not share their dates). The bars keep their own gaps and ranges, but no lasting trend or timing is
left, so a strategy living on a trend should land to the left of the real result. It does not change the status: a real result in
the middle of that cloud says that the shuffled bars do about as well as the order they came in.

## out_of_sample
Metrics from the split date onwards, next to buy and hold. **It is only unseen data if you did not look at it while designing the
strategy.** Each time you change the strategy and run `validate` again, it becomes less so.

## overfitting
Probability of backtest overfitting (Bailey, Borwein, Lopez de Prado, Zhu, 2017). Without a `grid` it is not applicable. Every variant of the `grid` is run over the
whole data; the returns are cut into `blocks`, and for each way of using half of them to choose, the chosen variant is ranked on
the other half. The probability is the share of splits where it lands in the lower half.

That figure alone is also high when all variants perform alike, because their ranking is then close to random. The check
therefore **fails only when the probability reaches 50% and the chosen variant loses money on the unused half in 20% of splits or
more** (`max_overfit_probability`, `max_unseen_loss`). It warns when either is true alone, or from 25%. It judges the act of
choosing among these variants, not one set of parameters. In simulations on synthetic random walks, grids with no skill failed
about half of the time (45% to 55%): **not failing is weak evidence.** A variant that never trades does not count as losing.

## deflated_sharpe
Bailey and Lopez de Prado (2014). With a declared `grid`, every combination is run before the split; the probability asks whether
the validated parameters beat the Sharpe ratio that the best of that many unskilled variants would show. Combinations are
correlated, and variants you tried by hand are not counted, nor is a validated set of parameters outside the grid.

**The number of trials is counted.** `optimize` and `hyperopt` write every combination they test (each counted once per market, however
often it is tried again there; the same settings on another market are another trial) to `results/trials.json`, per strategy name, and `validate` uses
`max(grid size, recorded combinations)` as the number of trials. The spread of the variants' Sharpe ratios still comes from the
grid; a strategy with no grid falls back on the Sharpe ratios recorded by the searches, and the check then says it is approximate
(searches of exits or on several pairs are not on the same scale as one market). The check prints where the number comes from.
The count only knows what went through `optimize` and `hyperopt`: anything you tried by hand, in another workspace or in your head
is still missing, so the number is a floor. Delete a strategy's entry in `results/trials.json` to start counting again (do it when
you change the idea, not when you dislike the figure). The hurdle
grows with how different the variants are from each other: adding variants that are bad or never trade raises it, and identical
variants bring it to zero. A long-only rule in a rising market can score high without timing
skill: read it together with `random_timing` and buy and hold.

## Several markets

`validate --symbols` runs the same eight checks. Causality cuts or alters all markets together; random timing shifts the whole
table of positions in time; the later data is compared with equal weights held; perturbation adds independent noise to each
market, which also loosens the links between them, so it is a harsher test for strategies that rely on those links. Stops are not
supported there, so `fill_detail` is "n/a": seven checks apply.


## The gates

Under the verdict, `validate` prints five plain gates, each with its own pass or fail, on the same run as the checks:

| Gate | Passes when |
|---|---|
| `min_trades` | at least 50 closed trades (`validate.min_trades`; on several markets it counts orders filled, since round trips are not tracked there) |
| `beats_buy_and_hold` | the total return over the whole data is above buying and holding once, both after fees and slippage |
| `positive_after_split` | the Sharpe ratio from the split date onwards is positive (the figures of the `out_of_sample` check, under another name so that the two lines are not mistaken for each other) |
| `return_vs_drawdown` | the total return is at least twice the worst drawdown (`validate.min_return_to_drawdown`); a loss never passes |
| `track_record` | the years of data reach the years needed to tell the Sharpe ratio from 0 at 95%, and at least `validate.min_track_record_years` (1); a Sharpe ratio that is not above 0 fails |

**They are not part of the verdict and do not change the exit code**: a strategy that misses a gate is not thereby rejected, and one
that passes all of them is not shown to work. They answer the questions most people ask first, in one place. A daily strategy with a
handful of trades will fail `min_trades` however good it looks: that says its figures rest on too few events. When the
causality check fails, the gates are "skipped". The first two rules, with the same code, and the drawdown rule are in `stress`.

## What the history allows to say

Under the gates (and in `backtest`), three figures put the result in proportion. None is a check and none changes a verdict.

- **The Sharpe ratio with its interval** (95%, with the skewness and kurtosis of the returns: Mertens; Bailey and López de Prado) and the years of data behind it. A Sharpe ratio of 0.33 over 6.8 years can be anywhere from slightly negative to above 1.
- **The years needed to tell it from 0** at 95% (MinTRL, Bailey and López de Prado). Both assume independent returns. Positions held for days make returns autocorrelated, which makes the interval too narrow and the years too few: read them as a minimum.
- **Alpha and beta** against the asset (one market): the regression of the strategy's returns on buy-and-hold's. Beta is the exposure, alpha the yearly return that is left, with a t statistic; the share of time in a position is shown. With a t statistic under 2 the text says that the return is what the exposure explains. The regression is indicative (returns are not normal), and no verdict depends on it.

## How many times the later data was looked at

`optimize` and `hyperopt` count the combinations they try (see `deflated_sharpe`). `validate` now also writes down each look at the part
after the split date, per strategy and per data (a fingerprint of the candles), in the same `results/trials.json`. From the second validation with
**different settings** on the same data, the output says so: each change was made after seeing that part, so `out_of_sample` and
`positive_after_split` are less unseen than they were. Running the very same command again is not a new look. `backproof trials -s NAME` prints the journal.
This count is information: it is not added to the trials of the deflated Sharpe ratio, so no existing verdict changes.

## The signal test

`backproof signal-test -s X --pairs A/B C/D --horizon 5` looks at the entry signals alone: the average return over the next 5 bars after each entry, minus the average of all bars (so a rising market does not count), and how often random bars do as well
(a permutation test, `--runs 2000`). It says nothing about costs, stops or slots: it asks only whether the entries carry information. A strategy whose entries show none has nothing for hyperopt to find.


## The slippage model (optional)

By default every fill pays the fixed `slippage` of `backproof.json`. With `--slippage-model` (or `"slippage_model": true`, with
`slippage_impact`, 1.0 by default, and `slippage_window`, 20 bars by default) each order also pays

    impact * volatility * sqrt(order value / usual candle value), at most 5%

where `volatility` is the standard deviation of the last bar returns and the usual candle value is the average volume times price of the
last bars, both known at the close before the order (never the bar it fills in). A big order in a quiet, thin market costs the
most; a small one in a deep market costs about the fixed slippage. It applies to stops and targets too, to `backtest`, `validate`,
`stress`, `optimize`, `walk-forward` and the machine-learning commands on one or several markets (`--symbols`), and the `costs` check
multiplies it with the other costs. The multi-pair backtest, `hyperopt`, `paper` and `trade` refuse it instead of ignoring it.

**It is not an order-book simulator.** What it leaves out: the intraday depth of the book (a daily candle's volume does not say
how thin the market was when you traded), the bid-ask spread (the fixed `slippage` stands in for it), queue position, partial fills,
latency, and the lasting effect of your own orders on the price. The volume must be the real traded volume in the same unit as your
orders, from the venue you would trade on; a file without volume (missing, zero or constant) is refused. `impact` is a number you
choose, not a calibrated one: use it to see how fast a result melts as orders grow compared with the market, not to forecast costs.
