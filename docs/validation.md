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
The backtest at 0, 1, 2 and 3 times the configured fee and slippage.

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
correlated, and variants you tried by hand are not counted, nor is a validated set of parameters outside the grid. The hurdle
grows with how different the variants are from each other: adding variants that are bad or never trade raises it, and identical
variants bring it to zero. A long-only rule in a rising market can score high without timing
skill: read it together with `random_timing` and buy and hold.

## Several markets

`validate --symbols` runs the same eight checks. Causality cuts or alters all markets together; random timing shifts the whole
table of positions in time; the later data is compared with equal weights held; perturbation adds independent noise to each
market, which also loosens the links between them, so it is a harsher test for strategies that rely on those links. Stops are not
supported there, so `fill_detail` is "n/a": seven checks apply.


## The signal test

`backproof signal-test -s X --pairs A/B C/D --horizon 5` looks at the entry signals alone: the average return over the next 5 bars after each entry, minus the average of all bars (so a rising market does not count), and how often random bars do as well
(a permutation test, `--runs 2000`). It says nothing about costs, stops or slots: it asks only whether the entries carry information. A strategy whose entries show none has nothing for hyperopt to find.
