# Trusting a result: Validate

Most strategies that look good on past data are good only by luck. *Validate* runs eight checks and gives a verdict.

| Check | The question |
|---|---|
| Causality | Does the strategy use information it could not have had? (It re-runs on cut data and compares.) |
| Costs | Does it still make money with higher fees and slippage? |
| Fill order | Does the result depend on the order of prices inside a bar? |
| Random timing | Is the timing of the entries better than random entries? |
| Perturbed prices | Does it survive small changes to the prices? |
| Out of sample | Does it work on data it was not designed on? |
| Deflated Sharpe | After counting how many versions were tried, is the Sharpe ratio still above luck? |
| Overfitting | How likely is it that the best version was picked by chance? |

**Rejected** means a check failed: do not trade it as it is. **Not rejected** means the checks did not break it; that does not show it will make money.

## Hyperopt and honesty

Hyperopt searches settings. The best of many tries always looks good, so backproof keeps the last 30% of the data out of the search and shows how the best candidates did on it. The more candidates tried, the more you should distrust the best.
