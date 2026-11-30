# The validation checks

Thresholds are in `backproof.json` under `validate`. Every random step uses the configured `seed`, so a report can be reproduced.

## causality
The strategy is run on the full data, then on data cut at several dates, then on data altered after those dates. Decisions before
the date must be identical. This catches `shift(-1)`, statistics computed over the whole sample, and unseeded randomness.
It cannot see information that is already inside your price file (a survivor-only list of symbols, adjusted or revised data), or
future data fetched from somewhere else by the strategy itself. If it fails, the other checks are skipped.

## costs
The backtest at 0, 1, 2 and 3 times the configured fee and slippage.

## fill_detail
Only meaningful for strategies with `stop_loss` or `take_profit`. The strategy is run assuming the stop comes first when a bar
reaches both, then assuming the target does, and with `--detail` on the finer data. It fails when profit or loss depends on that
order and no finer data settles it in favour of profit; with finer data on the profit side it warns. A strategy that loses either
way passes this check: `costs` is the one that rejects it. The `costs` and `random_timing` checks use the finer data too.

## random_timing
The strategy's own positions are shifted in time by random offsets and replayed. Exposure and number of changes stay about the
same; only the timing is destroyed. The p-value is the share of shifted versions with at least the same Sharpe ratio. A position
that never changes has no timing to test and fails. The shifts are not independent draws, so treat the p-value as approximate.

## perturbed_prices
Noise, a fraction of daily volatility, is added to each day's return, and the strategy is re-run. Passing mostly shows that the
result does not hang on exact prices.

## out_of_sample
Metrics from the split date onwards, next to buy and hold. **It is only unseen data if you did not look at it while designing the
strategy.** Each time you change the strategy and run `validate` again, it becomes less so.

## overfitting
Probability of backtest overfitting (Bailey, Borwein, Lopez de Prado, Zhu, 2017). Every variant of the `grid` is run over the
whole data; the returns are cut into `blocks`, and for each way of using half of them to choose, the chosen variant is ranked on
the other half. The figure is the share of splits where it lands in the lower half. Fails at 50% or more, warns at 25%. It judges
the act of choosing among these variants, not one set of parameters; very similar variants make the ranking noisy.
Choosing among variants with no skill scores about 50% on average, so pure noise stays under the threshold about half the time:
**a fail is informative, a pass is weak evidence.**

## deflated_sharpe
Bailey and Lopez de Prado (2014). With a declared `grid`, every combination is run before the split; the probability asks whether
the validated parameters beat the Sharpe ratio that the best of that many unskilled variants would show. Combinations are
correlated, and variants you tried by hand are not counted. A long-only rule in a rising market can score high without timing
skill: read it together with `random_timing` and buy and hold.

## Several markets

`validate --symbols` runs causality (all markets cut or altered together), costs, random timing (the whole table of positions
shifted in time) and the later data against equal weights held. There is no perturbation, deflated Sharpe ratio or overfitting
check there yet: not being rejected says less than for a single market.
