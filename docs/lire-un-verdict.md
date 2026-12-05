# Reading a verdict

What `backproof validate` prints, line by line, and what the words mean. Everything here is about **how far to trust a backtest**, not about
whether a strategy will make money: no check can show that. (Page in English like the rest of the documentation; the file name is French on purpose.)

## An annotated session

A real run of the example strategy `SmaCross` on the demo data (`backproof validate -s SmaCross`). Progress goes to stderr while it runs; the rest is the result.

```
> DEMONSTRATION DATA: DEMO_A is invented (random walks generated on your machine), not a real market. ...
```
The data is made up by `backproof init`. Nothing it says concerns a real asset. Real prices: `backproof download-data BTC/USDT`.

```
| causality        | PASS | decisions never depended on later data (8 cut points, data removed and altered) |
| costs            | PASS | still profitable with doubled costs (+34.6%, +41.3% as configured) |
| fill_detail      | N/A  | no stop or target: nothing depends on the order of prices inside a bar |
| random_timing    | FAIL | 10.3% of random timings do as well (Sharpe 0.33, random median -0.05) |
| perturbed_prices | PASS | Sharpe stays positive on 100% of 200 noisy histories ... |
| out_of_sample    | FAIL | from 2023-10-17: no positive risk-adjusted return (Sharpe -0.42 against -1.20 for buying and holding) |
| deflated_sharpe  | FAIL | 66.2% probability of beating what luck gives over 20 combination(s) ... |
| overfitting      | FAIL | the variant chosen on half the data ranks in the lower half of the other in 60% of 924 splits ... |
```
Eight checks. PASS means the check did not break the result; FAIL means it did; WARN is a doubt that does not decide; N/A means
the check does not apply (here there is no stop to test); SKIP means it was not run because `causality` failed.

```
**Verdict: REJECTED** (failed: random_timing, out_of_sample, deflated_sharpe, overfitting)

Rejected: do not rely on this backtest. The same positions taken at random times do about as well ...
```
REJECTED as soon as one check fails; the sentence under it says in plain words what each failed check means. `NOT REJECTED` means
no check broke the result. It is never "validated": passing does not show that the strategy will make money. The exit code is 1
when rejected: that is a normal result (the most common one), not a crash.

```
| min_trades           | FAIL | at least 50 closed trades | 16 closed trades |
| beats_buy_and_hold   | PASS | ahead of buying and holding, fees and slippage paid by both | +41.3% against -72.8% ... |
| positive_after_split | FAIL | positive risk-adjusted return after the split date | Sharpe -0.42 after the split date |
```
Five plain gates, a quick reading of the same run (the table above is shortened to three; the two others are `return_vs_drawdown` and `track_record`). **They do not change the verdict.** They exist because those are the questions
people ask first.

```
Report written to results/validate_SmaCross_DEMO_A.md (with a .json and a .png beside it); print it again with `backproof show-report ...`.
```

## What each check asks, and what a FAIL means

| Check | The question | If it fails |
|---|---|---|
| `causality` | Does any decision use data from the future? The data is cut and altered after several dates; decisions before the date must not change. | **Look-ahead**: every figure is meaningless. Look for `shift(-1)`, statistics over the whole sample, unseeded randomness. The other checks are skipped. |
| `costs` | Does the profit survive fees and slippage 0, 1, 2, 3 times? | The edge is thinner than the costs. Trade less often, or longer bars. |
| `fill_detail` | Does the sign of the result depend on guessing what happened first inside a bar (stop or target)? | Give finer data with `--detail`. |
| `random_timing` | Do the same positions, shifted to random moments, do as well? | The timing shows no skill: the result may come from being long in a rising market. |
| `perturbed_prices` | Does it survive a little noise on the prices? | It hangs on exact prices: overfitted. |
| `out_of_sample` | What happens after the split date (the last 30% of the data)? | It does not make money on data it was not chosen on. Only meaningful if you did not look at that part while designing the rule. |
| `deflated_sharpe` | After counting how many variants were tried (`optimize`, `hyperopt`, the `grid`), is the Sharpe ratio still better than luck? | The best of that many tries often looks this good by chance. |
| `overfitting` | Does the variant that looks best on half the data stay good on the other half? | Choosing among these variants does not carry over to new data. |

## The words

- **Backtest**: running a rule on past prices as if it had traded them. Orders fill at the next bar's open, with fees and slippage.
- **Return, per year**: total gain, and the same as a yearly rate.
- **Volatility**: how much the account moves, as a yearly standard deviation of returns.
- **Sharpe ratio**: return per unit of volatility, yearly (mean return over its standard deviation). 0 is no better than cash, 1 is decent, above 2 on a backtest is usually too good. Without an interval it is a noisy estimate: with a few years of data two Sharpe ratios of 0.3 and 0.9 can be the same strategy.
- **Sortino**: like Sharpe but counting only the downside moves.
- **Max drawdown**: the worst fall from a peak of the account to the next low, as a fraction. -50% means half of the peak was lost at some point.
- **Calmar**: yearly growth divided by the max drawdown.
- **Profit factor**: total of the winning trades divided by total of the losing ones.
- **Trades, closed trades**: the table's *Trades* counts orders (opening and closing a position is two); *Closed trades* counts positions that went round trip (the gate counts those).
- **Out of sample (hors échantillon)**: data the rule was not chosen on. `validate` keeps the last 30% (`validate.split`). Each time you change the rule after seeing it, that part is less unseen.
- **Look-ahead**: using information that was not yet known at the time of the decision.
- **Slippage**: the extra price paid because the order moves the market; fees are the exchange's charge.
- **Overfitting**: a rule tuned until it fits the past, noise included. It looks great on that past and nothing more.
- **Deflated Sharpe ratio**: the probability that a Sharpe ratio beats what the best of N unskilled variants would show, after correcting for the number N tried and for skewed returns. `results/trials.json` counts the combinations `optimize` and `hyperopt` try, so the check cannot be flattered by forgetting them.
- **Buy and hold**: buying once and doing nothing. A rule that does not beat it after costs, for the same risk, has little to offer.
- **Demonstration data (`DEMO_A`...)**: made-up random walks that `backproof init` creates so that everything works offline. They have no meaning as a market.
- **Gates**: the five quick questions under the verdict (enough trades, ahead of buying and holding after costs, positive after the split, return at least twice the worst drawdown, enough years of history to tell the Sharpe ratio from 0). They are shown, they do not decide.
- **Sharpe interval, years needed**: the range the Sharpe ratio could plausibly have given the length of the history, and how many years it would take to tell it from 0 (Bailey and López de Prado). Assumes independent returns, so it is a minimum.
- **Alpha, beta**: the regression of the strategy's returns on the asset's. Beta is the exposure to the asset; alpha is what is left, a year. Alpha with a t statistic under 2 cannot be told from 0: the return is what the exposure explains.

## What to do with a verdict

1. **Rejected for `causality`**: fix the look-ahead first; nothing else means anything.
2. **Rejected for anything else**: read the line, then `backproof stress -s NAME` (nearby settings, the order of the trades, market regimes).
3. **Not rejected**: that is the start, not the end. Try other markets and periods, run `backproof paper` for weeks, and read
   [validation.md](validation.md) for what each check cannot see.
